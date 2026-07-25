import uuid
from typing import List
from pydantic import BaseModel

class NodeMetadata(BaseModel):
    summary: str
    keywords: List[str]
    entities: List[str]
    has_tables: bool

def extract_logical_sections(md_text: str) -> list[dict]:
    """
    Splits markdown by headers and assigns a Node ID to each section.
    """
    lines = md_text.split('\n')
    nodes = []

    # Initialize the first node (for text before any headers)
    current_node = {
        "node_id": f"node_{uuid.uuid4().hex[:8]}", 
        "title": "Document Introduction", 
        "content": ""
    }

    for line in lines:
        # When we hit a new header, save the current node and start a new one
        if line.startswith("#"):
            if current_node["content"].strip():
                nodes.append(current_node)

            current_node = {
                "node_id": f"node_{uuid.uuid4().hex[:8]}",
                "title": line.strip('# ').strip(),
                "content": ""
            }
        else:
            current_node["content"] += line + "\n"

    # Append the final node
    if current_node["content"].strip():
        nodes.append(current_node)

    return nodes

# def enrich_nodes_with_metadata(raw_node: list[dict]) -> list[dict]:
#     """
#     Uses a lightweight LLM to summarize each section for the index.
#     """
#     print(f"Generating rich metadata for {len(raw_node)} sections...")

#     # We need to track the path (hierarchy) as we iterate
#     current_path = []

#     for node in raw_node:
#         content = node["content"].strip()
#         title = node["title"]

#         # --- 1. Hierarchy Tracking  ---
#         current_path = [title] 
#         node["section_path"] = current_path

#         # --- 2. LLM Metadata Generation ---
#         if len(content) < 50:
#             node["metadata"] = {
#                 "summary": content, 
#                 "keywords": [], 
#                 "entities": [], 
#                 "has_tables": False
#             }
#             continue

#         try:
#             # Use OpenAI's Structured Outputs to guarantee the JSON format
#             response = client.beta.chat.completions.parse(
#                 model="gpt-4o-mini",
#                 messages=[
#                     {"role": "system", "content": "Analyze this document section and extract the requested metadata."},
#                     {"role": "user", "content": content[:4000]}
#                 ],
#                 response_format=NodeMetadata,
#             )
            
#             # The response is now a strongly typed Pydantic object
#             metadata_obj = response.choices[0].message.parsed
            
#             node["metadata"] = metadata_obj.model_dump()
            
#         except Exception as e:
#             print(f"Metadata generation failed for {node['node_id']}: {e}")
#             node["metadata"] = {"summary": "Error generating metadata", "keywords": [], "entities": [], "has_tables": False}

#     return raw_node