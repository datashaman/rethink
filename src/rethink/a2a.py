import uvicorn
from pydantic_ai import Agent

from .agent import create_agent, AgentContext

agent: Agent[AgentContext, str] = create_agent()
app = agent.to_a2a()

def main():
    uvicorn.run(app, host="0.0.0.0", port=8000)

if __name__ == "__main__":
    main()
