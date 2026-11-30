"""NVIDIA NIM candidate registry; no production application imports."""
CANDIDATES = [
    {"id": "minimaxai/minimax-m3.1-flash", "rationale": "Flash tier offers a low-latency, agentic candidate."},
    {"id": "mistralai/mistral-large-4-1t-a52b", "rationale": "Large general model with likely strong instruction and tool use."},
    {"id": "nvidia/nemotron-3.5-lightning-30b-a3b", "rationale": "NVIDIA-hosted efficient reasoning candidate aimed at speed."},
]
TOOLS = [
 {"type":"function","function":{"name":"list_appointments","description":"List the authenticated user's appointments in a date range. Mock only.","parameters":{"type":"object","properties":{"start_date":{"type":"string","format":"date"},"end_date":{"type":"string","format":"date"}},"required":["start_date","end_date"],"additionalProperties":False}}},
 {"type":"function","function":{"name":"search_patients","description":"Search patients visible to authenticated user. Mock only.","parameters":{"type":"object","properties":{"query":{"type":"string","minLength":1}},"required":["query"],"additionalProperties":False}}},
 {"type":"function","function":{"name":"get_my_analytics","description":"Get analytics for authenticated user's clinic. Mock only.","parameters":{"type":"object","properties":{"period":{"type":"string","enum":["this_month","last_month"]}},"required":["period"],"additionalProperties":False}}},
 {"type":"function","function":{"name":"search_pubmed","description":"Search PubMed for research papers. Mock only.","parameters":{"type":"object","properties":{"query":{"type":"string","minLength":1}},"required":["query"],"additionalProperties":False}}},
]
