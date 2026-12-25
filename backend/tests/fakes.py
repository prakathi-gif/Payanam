"""Stand-ins for the model. No test ever calls a real one."""
import json

from payanam.llm.provider import LLM


class ScriptedLLM(LLM):
    """Answers with prepared text through the normal checking code."""

    def __init__(self, *answers, **kwargs):
        super().__init__(provider="ollama", use_cache=False, **kwargs)
        self.answers, self.prompts = list(answers), []

    def _send(self, body):
        self.prompts.append(body["messages"])
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return {"text": answer if isinstance(answer, str) else json.dumps(answer), "seconds": 0.1,
                "usage": {"input": 10, "output": 5}}
