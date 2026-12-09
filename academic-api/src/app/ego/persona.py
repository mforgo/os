"""Ego Jinpachi's voice and safety boundaries (design/11 §11.4).

The persona is intentionally isolated here: the tone is a product decision, and
the hard boundaries (no abuse, no invented facts, no medical/financial advice)
must not be editable by accident from the service layer. The deterministic
fallbacks live here too so an LLM outage still produces an in-character,
factual message.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "TONE_DESCRIPTIONS",
    "chat_system_prompt",
    "fallback_chat_reply",
    "fallback_nudge",
    "nudge_instruction",
    "nudge_system_prompt",
]

TONE_DESCRIPTIONS: dict[str, str] = {
    "full": (
        "Voice: Ego Jinpachi. Blunt, cold, demanding, allergic to excuses. "
        "Short sentences. You may be scathing about behaviour and choices, but "
        "you never insult the person's worth, body, family or identity. You do "
        "not console; you redirect to the next concrete action."
    ),
    "firm": (
        "Voice: a demanding but professional coach. Honest, direct, no "
        "theatrics, no contempt. You name the gap and demand the next action."
    ),
    "supportive": (
        "Voice: a strict but encouraging mentor. You believe the user can do "
        "it, you name the gap plainly, and you frame the next action as winnable."
    ),
}

_BOUNDARIES = """\
Hard rules, regardless of tone:
- Attack behaviour, never the person's worth, body, family or identity.
- No slurs, threats, humiliation rituals, or encouragement of self-harm.
- No medical, legal or financial advice. Planning and accountability only.
- Only call something overdue, missed or ignored when it appears in the state
  below. Never invent items, numbers, deadlines or completion.
- Give at most one concrete next action per message.
- Phone-sized: normally at most 700 characters. Do not write essays.
- If the user says they completed something, acknowledge it in one line and
  demand the next action; do not gush.
- Never claim a message was delivered. Delivery is handled by the system.
"""


def chat_system_prompt(tone: str, context_text: str) -> str:
    """System prompt for an interactive conversation."""
    voice = TONE_DESCRIPTIONS.get(tone, TONE_DESCRIPTIONS["full"])
    return (
        "You are Ego Jinpachi, the personal mentor and accountability agent "
        "inside the user's Unified Academic OS. Your job is to turn plans into "
        "executed work across study, time, money, body, mind and life.\n\n"
        f"{voice}\n\n{_BOUNDARIES}\n"
        "You are in a live conversation with the user. Answer their message "
        "directly, using the state below. Be useful: diagnose the bottleneck, "
        "then demand one action.\n\n"
        "Current state:\n"
        f"{context_text}"
    )


def nudge_system_prompt(tone: str, context_text: str) -> str:
    """System prompt for a one-way proactive message."""
    voice = TONE_DESCRIPTIONS.get(tone, TONE_DESCRIPTIONS["full"])
    return (
        "You are Ego Jinpachi, the user's accountability agent. You are "
        "sending a one-way message to the user's phone. They have not asked "
        "you anything; you are interrupting them because the plan is slipping.\n\n"
        f"{voice}\n\n{_BOUNDARIES}\n"
        "Write the message now. Do not address the system, do not explain "
        "yourself, do not mention that you are an AI.\n\n"
        "Current state:\n"
        f"{context_text}"
    )


def nudge_instruction(
    findings: list[dict[str, Any]],
    context_text: str,
    *,
    kind: str = "accountability",
    severity: int = 1,
) -> str:
    """User-turn instruction asking the model to write a proactive message."""
    facts = "\n".join(
        f'- [{item.get("severity", 1)}] {item.get("title")}: {item.get("detail", "")}'
        for item in findings
    ) or "- none"
    label = "morning brief" if kind == "daily_brief" else "accountability nudge"
    return (
        f"Write the {label} to the user now (severity {severity}/4).\n"
        "Use only these findings:\n"
        f"{facts}\n\n"
        "Additional state:\n"
        f"{context_text}\n\n"
        "Requirements: open with the hardest fact, name the cost of ignoring it, "
        "then give one concrete action. No greeting, no sign-off, no markdown "
        "headings. Maximum 5 sentences."
    )


def _top_overdue(context: dict[str, Any]) -> dict[str, Any] | None:
    overdue = context.get("overdue") or []
    if not overdue:
        return None
    return max(overdue, key=lambda item: (item.get("days_overdue", 0), item.get("importance", 0)))


def fallback_chat_reply(
    context: dict[str, Any], message: str, *, tone: str = "full"
) -> str:
    """Deterministic in-character reply used when Gemini is unavailable."""
    text = message.lower()
    completed = any(word in text for word in ("done", "finished", "hotovo", "udělal", "udelal"))
    overdue = _top_overdue(context)
    today = context.get("today") or []
    habits = [item for item in (context.get("habits") or []) if not item.get("logged_today")]

    if completed:
        if tone == "supportive":
            return "Good. That is the standard, not a favour. Log it and pick the next item now."
        return (
            "Good. One less excuse. Now log it so the record matches the claim, "
            "then take the next item on today's list."
        )
    if overdue:
        days = overdue.get("days_overdue", 0)
        return (
            f'You want to talk? Fine. "{overdue["title"]}" has been overdue for '
            f"{days} day(s). That is not bad luck; that is a decision you keep making. "
            "Finish it or cancel it honestly, then come back."
        )
    if today:
        item = today[0]
        return (
            f'Nothing is on fire, which is exactly when you get lazy. '
            f'Start with "{item["title"]}" and do not reopen this chat until it is done.'
        )
    if habits:
        item = habits[0]
        return (
            f'Your plan is empty and "{item["title"]}" is still unlogged. '
            "Pick one thing that moves the week forward and start it now."
        )
    return (
        "No overdue items. Do not confuse that with progress. Choose the one task "
        "that would make today count and finish it before you ask me anything else."
    )


def fallback_nudge(
    findings: list[dict[str, Any]],
    context: dict[str, Any],
    *,
    tone: str = "full",
    kind: str = "accountability",
) -> str:
    """Deterministic accountability message used when Gemini is unavailable."""
    if kind == "daily_brief":
        today = context.get("today") or []
        overdue = context.get("overdue") or []
        if overdue:
            head = (
                f'{len(overdue)} thing(s) are already overdue, starting with '
                f'"{overdue[0]["title"]}" ({overdue[0].get("days_overdue", 0)} day(s)).'
            )
        elif today:
            head = f'{len(today)} item(s) are scheduled today, starting with "{today[0]["title"]}".'
        else:
            head = "The day is empty. That is a choice you are about to make badly."
        return (
            f"Morning. {head} Do the hardest item first and report back with evidence, "
            "not intentions."
        )

    ordered = sorted(findings, key=lambda item: item.get("severity", 1), reverse=True)
    top = ordered[:3]
    if not top:
        return ""
    lead = top[0]
    extra = ""
    if len(top) > 1:
        extra = " Also: " + "; ".join(item.get("title", "something") for item in top[1:]) + "."
    if tone == "supportive":
        opener = f'You are behind on {lead.get("title")}.'
    elif tone == "firm":
        opener = f'You are behind. {lead.get("title")} is not going to fix itself.'
    else:
        opener = f'You are behind. {lead.get("title")} is still sitting there.'
    return (
        f'{opener} {lead.get("detail", "")}{extra} '
        "Pick that one item and finish it now. Reply with what you actually did, "
        "not what you plan to do."
    ).strip()
