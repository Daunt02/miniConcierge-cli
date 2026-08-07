<template>
  <div class="adapters-list">
    <h3>Available Execution Adapters</h3>
    <div class="adapter-card" v-if="scrapeStore.scrapeAllowed">
      <h4>ScrapeAllowed Adapter</h4>
      <p>Status: Active (Governed by Sentinel C3)</p>
      <div class="settings">
        <label>Max Crawls per Node:</label>
        <input type="number" v-model="scrapeStore.maxLimit" min="1" max="10" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { useScrapeStore } from '../store'

const scrapeStore = useScrapeStore()
</script>

<style scoped>
.adapter-card {
  border: 1px solid #374151;
  padding: 1rem;
  border-radius: 8px;
  background: #1f2937;
  color: #fff;
}
</style>
