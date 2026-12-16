"""Cheap local intent classification for graph routing.

Conversational messages (greetings, small talk, thanks, acknowledgements,
identity/capability questions) are answered directly with one lightweight LLM
request. They skip project discovery, code retrieval, run-level modification
approval, the dynamic tool loop, and the proposal/apply workflow.

Every other message defaults to the project workflow. Project cues (paths,
file names, errors, coding verbs, project terms) always win, so a greeting
prefixed to a real task such as "hi, fix app.py" is never downgraded to small
talk. Classification is deterministic and costs no tokens.
"""

from __future__ import annotations

import re

CONVERSATION = "conversation"
PROJECT = "project"

# Any of these makes the message project work even if it also contains a
# greeting or small-talk phrase.
_PROJECT_CUES = re.compile(
    r"@[\w./\\-]+"
    r"|[\\/]"
    r"|\b[\w-]+\.(?:py|pyi|js|jsx|ts|tsx|json|jsonc|md|txt|rst|ya?ml|toml|ini|cfg|conf|env"
    r"|html?|css|scss|less|sql|sh|bash|zsh|ps1|bat|cmd|java|kt|kts|scala|c|h|cc|cpp"
    r"|cxx|hpp|cs|go|rs|rb|php|swift|dart|lua|vue|svelte|xml|gradle|lock|dockerfile)\b"
    r"|\b(?:error|errors|exception|traceback|bug|bugs|debug|fix|refactor|code|codebase"
    r"|repo|repository|project|projects|workspace|file|files|folder|folders|directory"
    r"|directories|path|paths|module|modules|package|packages|dependency|dependencies"
    r"|import|imports|function|functions|method|methods|class|classes|variable|variables"
    r"|syntax|compile|build|test|tests|pytest|unittest|lint|format|formatter|command"
    r"|commands|terminal|shell|script|scripts|run|execute|install|git|commit|push|pull"
    r"|branch|diff|merge|rebase|readme|docs|documentation|api|endpoint|endpoints|database"
    r"|db|server|client|frontend|backend|component|components|route|routes|handler"
    r"|handlers|middleware|auth|authentication|login|signup|password|token|secret|config"
    r"|configuration|env|environment|deploy|deployment|docker|workflow|pipeline|source"
    r"|src|snippet|snippets|console|logs?|app|application|website|page|ui|style|styles"
    r"|change|changes|update|updates|create|add|write|edit|modify|delete|remove|rename"
    r"|move|search|find|inspect|analy[sz]e|check|review|explain|investigate|trace"
    r"|resolve|implement|optimize|improve|verify|validate|restart|start|stop"
    r"|wrong|broken|fail|fails|failing|failure|issue|issues|problem|problems|crash"
    r"|crashes|crashing|stuck)\b"
)

_GENERAL_QUESTION = re.compile(
    r"^(?:what|who|when|where|why|how|which|is|are|do|does|did|can|could|would"
    r"|should|will)\b"
)
_DEICTIC_REFERENCE = re.compile(
    r"\b(?:this|that|these|those|it|its|my|our|current|above|below|here|previous"
    r"|existing)\b"
)

_GREETING = (
    r"(?:hiya|hello|hi|hey|howdy|yo|greetings|sup"
    r"|good\s+(?:morning|afternoon|evening|day))"
)

_GREETING_CLAUSE = re.compile(
    rf"^{_GREETING}"
    r"(?:\s+(?:there|everyone|all|friend|buddy|bot|agent|hashcode|coding\s+agent))?$"
)

# Optional greeting at the start of an unpunctuated compound message such as
# "hi how are you".
_LEADING_GREETING = re.compile(
    rf"^{_GREETING}"
    r"(?:\s+(?:there|everyone|all|friend|buddy|bot|agent|hashcode|coding\s+agent))?\b\s*"
)

_SMALL_TALK = re.compile(
    r"^(?:"
    r"how\s+(?:are|r)\s+you(?:\s+(?:doing|today|now|these\s+days|lately|buddy|friend))*"
    r"|how\s+are\s+ya(?:\s+(?:doing|today))*"
    r"|how\s+you\s+doing(?:\s+(?:today|now))*"
    r"|how'?re\s+you(?:\s+(?:doing|today))*"
    r"|how(?:'s|\s+is)\s+it\s+going(?:\s+(?:today|now|for\s+you|with\s+you))*"
    r"|how(?:'s|\s+is)\s+everything(?:\s+(?:going|today|now))*"
    r"|how\s+have\s+you\s+been(?:\s+lately)?"
    r"|how\s+do\s+you\s+do"
    r"|how(?:'s|\s+was)\s+your\s+day(?:\s+(?:going|today))*"
    r"|how\s+is\s+your\s+day(?:\s+(?:going|today))*"
    r"|how\s+about\s+you"
    r"|what(?:'s|\s+is)\s+up(?:\s+(?:buddy|friend|there))?"
    r"|what(?:'s|\s+is)\s+new"
    r"|what(?:'s|\s+is)\s+going\s+on"
    r"|what\s+are\s+you\s+doing"
    r"|(?:are|r)\s+you\s+(?:there|awake|around|ok(?:ay)?|good|fine|well|ready)"
    r"|you\s+there"
    r"|ping"
    r"|you(?:\s+too)?"
    r"|same\s+to\s+you"
    r"|(?:i'?m|i\s+am)\s+(?:good|fine|well|ok(?:ay)?|great"
    r"|doing\s+(?:good|fine|well|great))(?:\s+(?:today|thanks?|thank\s+you|too))*"
    r"|(?:good|great|fine|not\s+bad|pretty\s+good)\s*,?\s*(?:thanks?|thank\s+you)"
    r"(?:\s+a\s+lot)?"
    r"|(?:no\s+)?(?:thanks?|thank\s+you(?:\s+(?:very|so)\s+much)?|thx|ty)"
    r"(?:\s+a\s+lot)?"
    r"|(?:ok|okay|k|cool|great|nice|awesome|perfect|got\s+it|understood"
    r"|sounds\s+good|sure|alright|all\s+right|fine|good|wonderful|amazing)"
    r"|who\s+are\s+you"
    r"|what\s+are\s+you"
    r"|what(?:'s|\s+is)\s+your\s+name"
    r"|introduce\s+yourself"
    r"|tell\s+me\s+(?:a\s+little\s+)?about\s+yourself"
    r"|what\s+can\s+you\s+do"
    r"|what\s+do\s+you\s+do"
    r"|what\s+are\s+your\s+capabilities"
    r"|how\s+can\s+you\s+help(?:\s+me)?"
    r"|how\s+do\s+you\s+work"
    r"|help(?:\s+me)?"
    r"|tell\s+me\s+(?:a\s+)?joke"
    r"|nice\s+to\s+meet\s+you"
    r"|(?:bye|goodbye|bye-?bye|see\s+you|see\s+ya|good\s+night|take\s+care|later|farewell)"
    r")$"
)

_CLAUSE_SPLIT = re.compile(r"[,\.!\?;\n]+|\s+(?:and|also)\s+|\s*&\s*", re.IGNORECASE)


def _normalize_clause(clause: str) -> str:
    """Lowercase a clause and strip punctuation/emoji while keeping words."""
    text = clause.casefold().replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[^\w\s'\-]+", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip(" -")
    return text


def is_conversational_request(text: str) -> bool:
    """Return True for casual small talk that needs no project context."""
    if not isinstance(text, str) or not text.strip():
        return False
    if _PROJECT_CUES.search(text.casefold()):
        return False

    normalized_clauses = [
        _normalize_clause(clause)
        for clause in _CLAUSE_SPLIT.split(text)
        if clause.strip()
    ]
    normalized_clauses = [clause for clause in normalized_clauses if clause]
    if not normalized_clauses:
        # Punctuation or emoji only: answer conversationally.
        return True

    expanded: list[str] = []
    for clause in normalized_clauses:
        match = _LEADING_GREETING.match(clause)
        if match and match.end() < len(clause):
            greeting = clause[: match.end()].strip()
            remainder = clause[match.end() :].strip()
            if greeting:
                expanded.append(greeting)
            if remainder:
                expanded.append(remainder)
        else:
            expanded.append(clause)

    if all(
        _GREETING_CLAUSE.fullmatch(clause) or _SMALL_TALK.fullmatch(clause)
        for clause in expanded
    ):
        return True

    # General-knowledge/chat questions without any project reference are also
    # answered directly instead of running project discovery.
    normalized_text = _normalize_clause(text)
    if _DEICTIC_REFERENCE.search(normalized_text):
        return False
    return bool(_GENERAL_QUESTION.match(normalized_text))


def classify_request_intent(text: str) -> str:
    """Return ``conversation`` for casual chat, otherwise ``project``."""
    return CONVERSATION if is_conversational_request(text) else PROJECT
