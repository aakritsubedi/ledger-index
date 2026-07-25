from typing import List
from pydantic import BaseModel, Field
from app.core.llm import generate_chat_completion

# The universal columns your application actually cares about
UNIVERSAL_COLUMNS = [
    "transaction_date", 
    "description", 
    "amount_out", 
    "amount_in", 
    "running_balance",
    "ignore" # For columns we don't care about, like check numbers
]

class ColumnMapping(BaseModel):
    bank_column_name: str = Field(description="The exact column header as it appears in the bank statement's markdown table")
    mapped_to: str = Field(description=f"Must be one of: {', '.join(UNIVERSAL_COLUMNS)}")

class BankProfile(BaseModel):
    bank_name: str = Field(description="The name of the bank or financial institution")
    table_headers: List[str] = Field(description="The markdown headers (e.g., 'Account Activity') that appear right before the transaction tables")
    column_mappings: List[ColumnMapping] = Field(description="Mapping of the bank's table columns to our universal schema")
    headers_and_footers: List[str] = Field(description="Repeated noise text found at the top or bottom of pages, like 'Page 1 of 5', 'Member FDIC', or the bank's phone number")


def generate_bank_profile(full_markdown: str) -> BankProfile:
    """
    Samples the top of the markdown document to generate a mapping profile.
    """
    print("Profiling bank statement format...")
    
    sample_text = full_markdown[:3000]

    system_prompt = """
    You are a financial data architect. Analyze the provided sample of a bank statement (in Markdown).
    Identify the bank, find the main transaction table, and map its columns to our universal schema.
    Also, identify any repeated header/footer text that should be ignored during data extraction.
    """

    profile = generate_chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": sample_text}
        ],
        response_format=BankProfile,
        temperature=0
    )
    
    if not isinstance(profile, BankProfile):
        raise TypeError("Expected a parsed BankProfile from the LLM client.")
    return profile
