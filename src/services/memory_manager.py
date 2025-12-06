from langgraph.checkpoint.memory import InMemorySaver


class MemoryManager:
    def __init__(self):
        self.global_checkpointer = InMemorySaver()

    def get_global_checkpointer(self):
        return self.global_checkpointer
