<template>
  <div class="cockpit-container">
    <header>
      <h2>Scrape Telemetry Cockpit</h2>
      <div class="status-indicator" :class="{ active: isCrawling }">
        Live Crawling
      </div>
    </header>
    
    <section class="metrics">
      <div class="metric">
        <label>Total Sites Crawled</label>
        <span>{{ scrapeStore.totalCrawled }} / {{ scrapeStore.maxLimit }}</span>
      </div>
      <div class="metric">
        <label>Active Rate</label>
        <span>1 req / {{ scrapeStore.cooldownMs / 1000 }}s</span>
      </div>
    </section>

    <section class="ledger">
      <h3>Crawl Receipts</h3>
      <ul>
        <li v-for="receipt in scrapeStore.telemetry" :key="receipt.checksum">
          {{ receipt.url }} - <strong>{{ receipt.status }}</strong>
        </li>
      </ul>
    </section>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useScrapeStore } from '../store'

const scrapeStore = useScrapeStore()

const isCrawling = computed(() => {
  return scrapeStore.activeDomain !== null
})
</script>

<style scoped>
.cockpit-container {
  background: #111827;
  color: #fff;
  border-radius: 8px;
  padding: 1rem;
}
.status-indicator {
  padding: 0.5rem;
  border-radius: 4px;
  background: #374151;
  transition: all 0.3s ease;
}
.status-indicator.active {
  background: #10b981;
  animation: pulse 1.5s infinite;
}
@keyframes pulse {
  0% { opacity: 1; }
  50% { opacity: 0.5; }
  100% { opacity: 1; }
}
</style>
