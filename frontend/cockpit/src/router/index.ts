import { createRouter, createWebHistory } from 'vue-router';
import Cockpit from '../components/Cockpit.vue';

const routes = [
  {
    path: '/',
    name: 'Home',
    component: Cockpit,
  },
];

export const router = createRouter({
  history: createWebHistory(),
  routes,
});
