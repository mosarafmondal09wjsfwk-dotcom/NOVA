from collections import deque
from threading import RLock


class ConversationContext:
    """Manage a small, temporary conversation history."""

    def __init__(self, max_messages=12, max_message_length=2000):
        self.max_messages = max_messages
        self.max_message_length = max_message_length
        self._messages = deque(maxlen=max_messages)
        self._lock = RLock()

    def add_message(self, role, content):
        if role not in ("user", "assistant"):
            return False

        content = str(content).strip()
        if not content:
            return False

        content = content[:self.max_message_length]

        with self._lock:
            self._messages.append({
                "role": role,
                "content": content
            })

        return True

    def get_history(self):
        with self._lock:
            return [message.copy() for message in self._messages]

    def clear(self):
        with self._lock:
            self._messages.clear()

    def message_count(self):
        with self._lock:
            return len(self._messages)


conversation_context = ConversationContext()
