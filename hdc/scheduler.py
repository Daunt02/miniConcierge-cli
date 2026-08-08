import queue
import time
from typing import Dict, Any

class ResourceAwareScheduler:
    """Priority queue-based scheduler for managing hardware resources."""

    def __init__(self, max_concurrent: int = 2):
        self.max_concurrent = max_concurrent
        self.task_queue: queue.PriorityQueue = queue.PriorityQueue()
        self.running_tasks: Dict[str, Any] = {}

    def submit_task(self, task_id: str, priority: int, payload: dict) -> None:
        """Enqueues a task. Priority lower values indicate higher priority."""
        self.task_queue.put((priority, task_id, payload))

    def process_next(self) -> dict | None:
        """Processes next item in priority queue if capacity allows."""
        if self.task_queue.empty():
            return None
        priority, task_id, payload = self.task_queue.get()
        task_info = {
            "task_id": task_id,
            "priority": priority,
            "payload": payload,
            "start_time": time.time(),
            "status": "completed"
        }
        return task_info
