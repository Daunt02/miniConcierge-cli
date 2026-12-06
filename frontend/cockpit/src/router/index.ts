import { createRouter, createWebHistory } from 'vue-router'
import Shell from '../components/layout/Shell.vue'

// The router is a mount shim only: one route renders the shell. It
// exists because the Vite starter shipped a router with a dead import
// (Cockpit.vue did not exist); R7 wires it to the shell instead of
// deleting it, so the router stays available to a future slice.
// Navigation authority is the window-manager store (Pinia), never the
// URL — URL routing remains an open design question (single-cockpit
// spec §6). No route other than '/' exists; no window state is read
// from or written to the URL.
const routes = [
  {
    path: '/',
    name: 'Home',
    component: Shell,
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})
