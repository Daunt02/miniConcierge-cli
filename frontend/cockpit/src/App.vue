<script setup lang="ts">
import { RouterView } from 'vue-router'
</script>

<template>
  <!-- The single route renders the shell (see router/index.ts). The
  window-manager store — not the URL — is the navigation authority. -->
  <RouterView />
</template>
