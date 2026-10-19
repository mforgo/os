//! apkg2fsrs CLI (design 03 §3.2): `inspect`, `import`, `export-sql`.
//!
//! ```text
//! apkg2fsrs import --input deck.apkg --output ./import.json --validate --report
//! apkg2fsrs inspect --input deck.apkg
//! apkg2fsrs export-sql --input deck.apkg --to ./cards_import.db
//! ```

use std::path::Path;
use std::process::ExitCode;

use clap::{Parser, Subcommand};

use apkg2fsrs::{ImportDocument, MigrationResult};

#[derive(Parser)]
#[command(
    name = "apkg2fsrs",
    version,
    about = "Import Anki .apkg, normalize to FSRS reviews, validate migration"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Extract an .apkg and print the migration report (counts, shortcut %)
    Inspect {
        /// Path to the .apkg file
        #[arg(long)]
        input: std::path::PathBuf,
        /// Print the report as JSON instead of a human table
        #[arg(long)]
        json: bool,
    },
    /// Import an .apkg into normalized FSRS JSON (migration paths 1–3)
    Import {
        #[arg(long)]
        input: std::path::PathBuf,
        #[arg(long)]
        output: std::path::PathBuf,
        /// Validate the migration; exit non-zero on failure
        #[arg(long)]
        validate: bool,
        /// Print the human-readable migration report to stdout
        #[arg(long)]
        report: bool,
    },
    /// Export an .apkg to a SQLite database suitable for the academic-api DB
    ExportSql {
        #[arg(long)]
        input: std::path::PathBuf,
        #[arg(long = "to")]
        to: std::path::PathBuf,
    },
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    match cli.command {
        Command::Inspect { input, json } => run_inspect(&input, json),
        Command::Import {
            input,
            output,
            validate,
            report,
        } => run_import(&input, &output, validate, report),
        Command::ExportSql { input, to } => run_export_sql(&input, &to),
    }
}

fn run_inspect(input: &Path, json: bool) -> ExitCode {
    match apkg2fsrs::inspect(input) {
        Ok(extraction) => {
            if json {
                match serde_json::to_string_pretty(&extraction.report) {
                    Ok(s) => println!("{s}"),
                    Err(e) => {
                        eprintln!("error: failed to serialize report: {e}");
                        return ExitCode::FAILURE;
                    }
                }
            } else {
                print!("{}", human_table(&extraction.report));
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("error[{}]: {e}", e.code());
            ExitCode::FAILURE
        }
    }
}

fn run_import(input: &Path, output: &Path, validate: bool, report: bool) -> ExitCode {
    let (_, result) = match apkg2fsrs::import(input) {
        Ok(pair) => pair,
        Err(e) => {
            eprintln!("error[{}]: {e}", e.code());
            return ExitCode::FAILURE;
        }
    };

    let document = ImportDocument::new(&result);
    match serde_json::to_string_pretty(&document) {
        Ok(json) => {
            if let Err(e) = std::fs::write(output, json) {
                eprintln!("error[io]: cannot write {}: {e}", output.display());
                return ExitCode::FAILURE;
            }
        }
        Err(e) => {
            eprintln!("error[serialize]: {e}");
            return ExitCode::FAILURE;
        }
    }

    if report {
        print!("{}", human_migration_report(&result));
    }

    if validate {
        let errors = apkg2fsrs::validate_migration(&result);
        if !errors.is_empty() {
            for e in &errors {
                eprintln!("validation: {e}");
            }
            eprintln!("validation failed ({} problem(s))", errors.len());
            return ExitCode::FAILURE;
        }
    }
    ExitCode::SUCCESS
}

fn run_export_sql(input: &Path, to: &Path) -> ExitCode {
    let (extraction, result) = match apkg2fsrs::import(input) {
        Ok(pair) => pair,
        Err(e) => {
            eprintln!("error[{}]: {e}", e.code());
            return ExitCode::FAILURE;
        }
    };
    match apkg2fsrs::export_sql(&result, &extraction, to) {
        Ok(()) => {
            let paths = result.report.migration_paths.unwrap_or_default();
            println!(
                "exported {} cards ({} fsrs_state, {} sm2, {} replay, {} new) -> {}",
                result.cards.len(),
                paths.fsrs_state,
                paths.sm2,
                paths.replay,
                paths.new,
                to.display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("error[{}]: {e}", e.code());
            ExitCode::FAILURE
        }
    }
}

fn human_migration_report(result: &MigrationResult) -> String {
    let report = &result.report;
    let paths = report.migration_paths.unwrap_or_default();
    let mut out = String::new();
    out.push_str("apkg2fsrs migration report\n");
    let rows: [(&str, String); 13] = [
        ("input", report.source.input.clone()),
        ("checksum sha256", report.source.checksum_sha256.clone()),
        ("collection format", report.source.collection_format.clone()),
        ("cards migrated", report.counts.cards.to_string()),
        ("reviews", report.counts.reviews.to_string()),
        ("path 1 fsrsState", paths.fsrs_state.to_string()),
        ("path 2 sm2", paths.sm2.to_string()),
        ("path 3 replay", paths.replay.to_string()),
        ("new (no history)", paths.new.to_string()),
        (
            "shortcut used",
            format!("{:.1}%", report.shortcut_used_percent),
        ),
        ("skipped", report.skipped.len().to_string()),
        ("warnings", report.warnings.len().to_string()),
        ("notes", report.counts.notes.to_string()),
    ];
    let width = rows.iter().map(|(k, _)| k.len()).max().unwrap_or(0);
    for (k, v) in rows {
        out.push_str(&format!("  {k:width$} : {v}\n"));
    }
    for w in &report.warnings {
        out.push_str(&format!("  warning        : {w}\n"));
    }
    for s in &report.skipped {
        out.push_str(&format!("  skipped {} {:?} : {}\n", s.kind, s.id, s.reason));
    }
    out
}

fn human_table(report: &apkg2fsrs::MigrationReport) -> String {
    let mut out = String::new();
    out.push_str("apkg2fsrs inspect report\n");
    let rows: [(&str, String); 14] = [
        ("input", report.source.input.clone()),
        ("checksum sha256", report.source.checksum_sha256.clone()),
        ("collection format", report.source.collection_format.clone()),
        (
            "col schema ver",
            report
                .source
                .col_ver
                .map(|v| v.to_string())
                .unwrap_or_else(|| "unknown".into()),
        ),
        ("cards", report.counts.cards.to_string()),
        ("notes", report.counts.notes.to_string()),
        ("reviews", report.counts.reviews.to_string()),
        ("skipped cards", report.counts.skipped_cards.to_string()),
        ("skipped reviews", report.counts.skipped_reviews.to_string()),
        (
            "cards with fsrsState",
            report.counts.cards_with_fsrs_state.to_string(),
        ),
        (
            "shortcut used",
            format!("{:.1}%", report.shortcut_used_percent),
        ),
        ("note types", report.note_types.len().to_string()),
        ("skipped", report.skipped.len().to_string()),
        ("warnings", report.warnings.len().to_string()),
    ];
    let width = rows.iter().map(|(k, _)| k.len()).max().unwrap_or(0);
    for (k, v) in rows {
        out.push_str(&format!("  {k:width$} : {v}\n"));
    }
    for w in &report.warnings {
        out.push_str(&format!("  warning        : {w}\n"));
    }
    for s in &report.skipped {
        out.push_str(&format!("  skipped {} {:?} : {}\n", s.kind, s.id, s.reason));
    }
    out
}
