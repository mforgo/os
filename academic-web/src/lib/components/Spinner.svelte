<script lang="ts">
  let { size = 16, label = 'Loading' }: { size?: number; label?: string } = $props();
</script>

<span class="spinner" style={`width:${size}px;height:${size}px`} aria-label={label} role="status"></span>
