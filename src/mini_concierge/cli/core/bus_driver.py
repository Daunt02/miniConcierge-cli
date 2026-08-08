"""
BusDriver Execution Dispatcher - Implements a thread-safe circular ring-buffer
for topological DAG plan node dispatch.
"""
from __future__ import annotations

import threading
from typing import Any, List, Optional
from mini_concierge.cli.core.dag_ir import DagNode

class BusDriverCircularQueue:
    """
    Thread-safe bounded circular queue (ring-buffer) of size N=1024.
    """
    def __init__(self, capacity: int = 1024):
        self.capacity = capacity
        self.buffer: List[Optional[Any]] = [None] * capacity
        self.head = 0
        self.tail = 0
        self.count = 0
        self.lock = threading.Lock()
        self.not_empty = threading.Condition(self.lock)
        self.not_full = threading.Condition(self.lock)

    def enqueue(self, item: Any, timeout: Optional[float] = None) -> bool:
        """
        Enqueues an item into the circular buffer. Blocks if full.
        """
        with self.not_full:
            while self.count >= self.capacity:
                if not self.not_full.wait(timeout):
                    return False
            self.buffer[self.tail] = item
            self.tail = (self.tail + 1) % self.capacity
            self.count += 1
            self.not_empty.notify()
            return True

    def dequeue(self, timeout: Optional[float] = None) -> Optional[Any]:
        """
        Dequeues an item from the circular buffer. Blocks if empty.
        """
        with self.not_empty:
            while self.count == 0:
                if not self.not_empty.wait(timeout):
                    return None
            item = self.buffer[self.head]
            self.buffer[self.head] = None
            self.head = (self.head + 1) % self.capacity
            self.count -= 1
            self.not_full.notify()
            return item

    def size(self) -> int:
        with self.lock:
            return self.count

    def is_empty(self) -> bool:
        with self.lock:
            return self.count == 0

    def is_full(self) -> bool:
        with self.lock:
            return self.count == self.capacity

    def get_occupancy_ratio(self) -> float:
        """Returns the ratio of active items inside the circular queue."""
        with self.lock:
            return float(self.count) / float(self.capacity)

    def trigger_backpressure(self) -> bool:
        """Returns True if the queue occupancy ratio exceeds 80% indicating backpressure is needed."""
        return self.get_occupancy_ratio() > 0.8

