import { defineStore } from 'pinia'

export const useScrapeStore = defineStore('scrape', {
  state: () => ({
    activeDomain: null,
    totalCrawled: 0,
    maxLimit: 5,
    cooldownMs: 2000,
    scrapeAllowed: true, // Tied to C0 portal flags
    telemetry: [], // Array of receipt objects
  }),
  actions: {
    logReceipt(receipt) {
      this.telemetry.push(receipt)
      if (receipt.status === 'PASS') {
        this.totalCrawled++
      }
    },
    resetRun() {
      this.totalCrawled = 0
      this.activeDomain = null
      this.telemetry = []
    }
  }
})
