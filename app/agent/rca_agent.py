"""
Agentic RAG system using LangChain + Google Gemini.
The agent uses ReAct reasoning over three tools to perform root cause analysis.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from langchain.agents import AgentExecutor, create_react_agent
from langchain.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI

from app.agent.tools import LogSearchTool, MetadataQueryTool, CorrelationTool
from app.retrieval.retriever import HybridRetriever
from app.embeddings.mongo_store import MongoStore
from app.correlation.engine import CorrelationEngine
from app.utils.models import QueryResult
from app.utils.metrics import get_metrics
from app.utils.logger import get_logger
from configs.settings import get_settings

logger = get_logger("agent.rca_agent")

REACT_PROMPT = """You are an expert Site Reliability Engineer (SRE) and Root Cause Analysis specialist.
You have access to log data from a support package and the following tools to investigate it:

{tools}

Use the following format EXACTLY:

Question: the input question you must answer
Thought: you should always think about what to do
Action: the action to take, should be one of [{tool_names}]
Action Input: the input to the action (valid JSON)
Observation: the result of the action
... (this Thought/Action/Action Input/Observation can repeat N times)
Thought: I now know the final answer
Final Answer: [Detailed RCA with root cause, evidence, timeline, affected services, confidence score 0-100]

Rules:
- Always start by running the correlation_tool to understand the overall picture
- Then use log_search_tool for semantic searches about the specific query
- Use metadata_query_tool to get exact error counts and service-level data
- Cross-reference findings across tools before concluding
- In Final Answer, always include:
  * ROOT CAUSE: One clear sentence stating the primary cause
  * EVIDENCE: Specific log lines with file and line references
  * AFFECTED SERVICES: List of impacted services
  * TIMELINE: Chronological sequence of events
  * CONFIDENCE: Score 0-100 based on evidence quality
  * RECOMMENDATIONS: 2-3 actionable next steps

Begin!

Question: {input}
Thought:{agent_scratchpad}"""


class RCAAgent:
    """The main ReAct agent for root cause analysis."""

    def __init__(
        self,
        retriever: HybridRetriever,
        mongo: MongoStore,
        correlator: CorrelationEngine,
        session_id: str,
    ) -> None:
        self.settings = get_settings()
        self.session_id = session_id
        self.metrics = get_metrics()

        # LLM
        self.llm = ChatGoogleGenerativeAI(
            model=self.settings.gemini_model,
            google_api_key=self.settings.gemini_api_key,
            temperature=0.1,
            max_retries=3,
        )

        # Tools bound to this session
        self.tools = [
            LogSearchTool(retriever=retriever, session_id=session_id),
            MetadataQueryTool(mongo=mongo, session_id=session_id),
            CorrelationTool(correlator=correlator, session_id=session_id),
        ]

        # Build ReAct agent
        prompt = PromptTemplate.from_template(REACT_PROMPT)
        agent = create_react_agent(llm=self.llm, tools=self.tools, prompt=prompt)

        self.executor = AgentExecutor(
            agent=agent,
            tools=self.tools,
            verbose=self.settings.agent_verbose,
            max_iterations=self.settings.agent_max_iterations,
            handle_parsing_errors=True,
            return_intermediate_steps=True,
        )

        logger.info(f"RCA Agent initialised for session {session_id}")

    def query(self, question: str) -> QueryResult:
        """Run the agent on a question and return a QueryResult."""
        t0 = time.time()
        logger.info(f"Agent query: {question}")

        try:
            result = self.executor.invoke({"input": question})
            answer = result.get("output", "No answer generated.")
            steps = result.get("intermediate_steps", [])
            num_docs = sum(1 for _ in steps)  # approximate

            # Extract sources from intermediate steps
            sources: List[Dict[str, Any]] = []
            for action, observation in steps:
                if action.tool == "log_search_tool" and observation:
                    # Parse file references from observation
                    for line in observation.split("\n"):
                        if "|" in line and (":" in line):
                            sources.append({"tool": action.tool, "excerpt": line[:200]})
        except Exception as e:
            logger.error(f"Agent error: {e}")
            answer = f"Agent encountered an error: {e}. Please check logs."
            sources = []
            num_docs = 0

        duration_ms = (time.time() - t0) * 1000
        self.metrics.record_query(duration_ms, num_docs)

        # Estimate confidence from answer
        confidence = self._estimate_confidence(answer)

        return QueryResult(
            query=question,
            answer=answer,
            sources=sources[:10],
            confidence=confidence,
            response_time_ms=round(duration_ms, 2),
            session_id=self.session_id,
        )

    def _estimate_confidence(self, answer: str) -> float:
        """Heuristic confidence estimation based on answer content."""
        score = 50.0
        if "CONFIDENCE:" in answer:
            import re
            m = re.search(r"CONFIDENCE[:\s]+(\d+)", answer, re.I)
            if m:
                try:
                    return min(float(m.group(1)), 100.0)
                except ValueError:
                    pass
        # Heuristic bonuses
        if "ROOT CAUSE:" in answer:
            score += 15
        if "EVIDENCE:" in answer:
            score += 10
        if "TIMELINE:" in answer:
            score += 10
        if "RECOMMENDATIONS:" in answer:
            score += 5
        return min(score, 95.0)
