from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from app.config import settings


class Verdict(BaseModel):
    """Security verdict for one code snippet."""

    risky: bool = Field(description="True if the code has a security problem")
    reason: str = Field(description="One sentence explaining why")


llm = ChatGroq(model=settings.groq_model, temperature=0)
checker = llm.with_structured_output(Verdict)
print(checker.invoke("Review this code for security problems: subprocess.call(user_input, shell=True)"))