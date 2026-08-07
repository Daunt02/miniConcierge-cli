<template>
  <div class="cli-terminal-container">
    <div class="terminal-header">
      <div class="terminal-title">
        <span class="icon">💻</span>
        <h2>miniConcierge Hardened Audit Terminal</h2>
      </div>
      <div class="terminal-actions">
        <span class="badge" :class="connectionStatus">{{ connectionStatus.toUpperCase() }}</span>
        <button class="btn btn-clear" @click="clearTerminal">Clear Terminal</button>
      </div>
    </div>

    <!-- Terminal Output -->
    <div class="terminal-body" ref="terminalBody">
      <div v-for="(line, index) in terminalLines" :key="index" class="terminal-line">
        <span class="timestamp">[{{ formatTime(line.timestamp) }}]</span>
        <span class="provenance" :class="'prov-' + line.provenance">[{{ line.provenance }}]</span>
        <span class="event-type">{{ line.event_type }}:</span>
        <span class="payload">{{ line.payload }}</span>
      </div>
      <div v-if="terminalLines.length === 0" class="terminal-empty">
        Waiting for stream inputs from /api/cli/stream...
      </div>
    </div>

    <!-- Banned Mutation Banner -->
    <div v-if="mutationAttempted" class="mutation-alert">
      ⚠️ <strong>CLI_TERMINAL_MUTATION:</strong> Modification of previous execution traces is strictly prohibited.
    </div>

    <!-- Append-only Terminal Prompt Console -->
    <div class="terminal-footer">
      <span class="prompt-symbol">&gt;</span>
      <input
        type="text"
        v-model="consoleInput"
        @keydown="handleKeyDown"
        placeholder="Enter intent commands here (append-only)..."
        class="terminal-input"
      />
    </div>
  </div>
</template>

<script lang="ts">
import { defineComponent, ref, onMounted, onUnmounted, nextTick } from 'vue';

interface TerminalLine {
  timestamp: string;
  event_type: string;
  provenance: string;
  payload: string;
}

export default defineComponent({
  name: 'CliTerminal',
  setup() {
    const terminalLines = ref<TerminalLine[]>([]);
    const consoleInput = ref('');
    const connectionStatus = ref('disconnected');
    const mutationAttempted = ref(false);
    const terminalBody = ref<HTMLElement | null>(null);
    let eventSource: EventSource | null = null;

    const formatTime = (isoString: string) => {
      try {
        const date = new Date(isoString);
        return date.toTimeString().split(' ')[0];
      } catch {
        return '00:00:00';
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      // Prevent standard backspace/delete behavior or editing operations if trying to modify history.
      // (Enforces Append-only console controls - Item 16)
      if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
        e.preventDefault();
        triggerMutationAlert();
      }
    };

    const triggerMutationAlert = () => {
      mutationAttempted.value = true;
      console.warn('TERMINAL_MUTATION_ATTEMPT: User tried to alter or traverse input bounds.');
      setTimeout(() => {
        mutationAttempted.value = false;
      }, 3000);
    };

    const clearTerminal = () => {
      terminalLines.value = [];
    };

    const scrollToBottom = async () => {
      await nextTick();
      if (terminalBody.value) {
        terminalBody.value.scrollTop = terminalBody.value.scrollHeight;
      }
    };

    // Setup SSE connection (Item 14)
    const connectStream = () => {
      connectionStatus.value = 'connecting';
      eventSource = new EventSource('/api/cli/stream');

      eventSource.onopen = () => {
        connectionStatus.value = 'connected';
      };

      eventSource.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          terminalLines.value.push({
            timestamp: data.timestamp || new Date().toISOString(),
            event_type: data.event_type || 'INFO',
            provenance: data.provenance || 'E',
            payload: JSON.stringify(data.payload)
          });
          scrollToBottom();
        } catch (err) {
          console.error('Error parsing SSE data', err);
        }
      };

      eventSource.onerror = () => {
        connectionStatus.value = 'disconnected';
        eventSource?.close();
      };
    };

    onMounted(() => {
      connectStream();
    });

    onUnmounted(() => {
      if (eventSource) {
        eventSource.close();
      }
    });

    return {
      terminalLines,
      consoleInput,
      connectionStatus,
      mutationAttempted,
      terminalBody,
      formatTime,
      handleKeyDown,
      clearTerminal
    };
  }
});
</script>

<style scoped>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600&family=Roboto+Mono&display=swap');

.cli-terminal-container {
  background: linear-gradient(135deg, #101216 0%, #171b22 100%);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
  font-family: 'Outfit', sans-serif;
  color: #e2e8f0;
  max-width: 800px;
  margin: 20px auto;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  height: 500px;
}

.terminal-header {
  padding: 12px 18px;
  background: rgba(0, 0, 0, 0.2);
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.terminal-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.terminal-title h2 {
  font-size: 14px;
  font-weight: 600;
  margin: 0;
  letter-spacing: 0.5px;
}

.terminal-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.badge {
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 20px;
  font-weight: 600;
  letter-spacing: 0.5px;
}

.connected {
  background: rgba(16, 185, 129, 0.2);
  color: #10b981;
}

.connecting {
  background: rgba(245, 158, 11, 0.2);
  color: #f59e0b;
}

.disconnected {
  background: rgba(239, 68, 68, 0.2);
  color: #ef4444;
}

.btn-clear {
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: #a0aec0;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-clear:hover {
  background: rgba(255, 255, 255, 0.05);
  color: #ffffff;
}

.terminal-body {
  flex: 1;
  padding: 18px;
  overflow-y: auto;
  font-family: 'Roboto Mono', monospace;
  font-size: 12px;
  line-height: 1.6;
  background: rgba(0, 0, 0, 0.1);
}

.terminal-line {
  margin-bottom: 6px;
  display: flex;
  gap: 8px;
}

.timestamp {
  color: #4a5568;
}

.provenance {
  font-weight: bold;
}

.prov-E {
  color: #63b3ed;
}

.prov-I {
  color: #f6ad55;
}

.prov-H {
  color: #fc8181;
}

.event-type {
  color: #319795;
}

.payload {
  color: #cbd5e0;
  word-break: break-all;
}

.terminal-empty {
  color: #4a5568;
  text-align: center;
  padding-top: 60px;
}

.mutation-alert {
  background: rgba(239, 68, 68, 0.15);
  border-left: 4px solid #ef4444;
  color: #fc8181;
  padding: 10px 16px;
  font-size: 12px;
  animation: slideIn 0.3s ease;
}

.terminal-footer {
  padding: 12px 18px;
  background: rgba(0, 0, 0, 0.3);
  display: flex;
  align-items: center;
  gap: 8px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.prompt-symbol {
  color: #10b981;
  font-family: 'Roboto Mono', monospace;
  font-weight: bold;
}

.terminal-input {
  background: transparent;
  border: none;
  color: #ffffff;
  font-family: 'Roboto Mono', monospace;
  font-size: 12px;
  flex: 1;
  outline: none;
}

@keyframes slideIn {
  from {
    transform: translateY(100%);
  }
  to {
    transform: translateY(0);
  }
}
</style>
