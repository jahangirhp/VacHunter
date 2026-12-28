"""Conservative AI agent harness evidence shared by discovery and reports."""
import re

SKILL = 'AI harness engineering'
# A generic harness (wiring, automotive, test fixtures) is not an AI harness.
AI_CONTEXT = re.compile(
    r'\b(?:llms?|large language models?|language models?|agentic(?: ai)?|'
    r'ai[- ]agents?|coding[- ]agents?|ai coding[- ]agents?|generative ai|genai|'
    r'model context protocol)\b', re.I)
EXPLICIT = re.compile(
    r'\b(?:ai|llms?|language models?|agentic(?: ai)?|(?:ai |coding )?agents?)'
    r'[- ]+(?:(?:coding|evaluation|eval|test|execution)[- ]+)?harness(?:es)?\b'
    r'|\b(?:evaluation|eval|test|execution) harness(?:es)? (?:for|to (?:evaluate|test|run)) '
    r'(?:the )?(?:llms?|ai agents?|coding agents?|agentic ai|language models?)\b'
    r'|\b(?:ai coding|coding|ai) agents? (?:execution|developer tooling|infrastructure)\b'
    r'|\b(?:llms?|ai agents?|coding agents?)[- ]+(?:evaluation|eval)\b', re.I)
CONTEXTUAL = re.compile(
    r'\b(?:sandbox(?:ed|ing|es)?|guardrails?|tool (?:calling|orchestration|permissions)|'
    r'context management|execution isolation|function calling|evaluation harness(?:es)?|eval harness(?:es)?|'
    r'agent (?:execution|orchestration|evaluation|infrastructure|observability))\b', re.I)
HARDWARE_HARNESS = re.compile(
    r'\b(?:wir(?:e|ing)|cable|electrical|automotive|vehicle)[- ]+harness(?:es)?\b', re.I)
TITLE_ROLE = re.compile(r'\b(?:engineer(?:ing)?|developer|architect|specialist|lead)\b', re.I)
TITLE_CONTEXT = re.compile(
    r'\b(?:agentic engineering|ai agents?|coding agents?|llm evaluation|ai developer tooling)\b', re.I)


def has_ai_harness(text):
    """Match specific evidence on the same line/sentence, not just anywhere in an ad."""
    for clause in re.split(r'[\n;]|[.!?]\s+', text):
        if EXPLICIT.search(clause):
            return True
        if not HARDWARE_HARNESS.search(clause) and AI_CONTEXT.search(clause) and CONTEXTUAL.search(clause):
            return True
    return False


def is_harness_title(title):
    """Recognize relevant emerging engineering titles even before skill evidence is known."""
    return bool(TITLE_ROLE.search(title) and (has_ai_harness(title) or TITLE_CONTEXT.search(title)))
