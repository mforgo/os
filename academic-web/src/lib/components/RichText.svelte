<script lang="ts">
  let { html, class: className = '' }: { html: string; class?: string } = $props();
</script>

<div class="rich-text {className}">{@html html}</div>
