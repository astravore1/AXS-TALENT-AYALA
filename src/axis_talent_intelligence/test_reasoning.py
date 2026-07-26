import os
from agents.llm_chain import openrouter_chat_with_reasoning
from dotenv import load_dotenv

# Load env variables to ensure OPENROUTER_API_KEY is available
load_dotenv()

def test_axs_talent_reasoning():
    print("Testing OpenRouter reasoning for AXS Talent...\n")
    
    # Candidate profile context for the AI
    candidate_profile = """
    Candidate: Jane Doe
    Current Role: Frontend Developer (2 years)
    Skills: HTML, CSS, React
    Certifications: None
    """
    
    target_role = "Senior Full Stack Engineer (Python, React, AWS)"
    
    messages = [
        {
            "role": "system",
            "content": "You are the AXS Talent Predictive Matchmaker. You evaluate candidates against target roles. Think step-by-step before giving your final match confidence."
        },
        {
            "role": "user", 
            "content": f"Evaluate this candidate for the {target_role} role.\n\n{candidate_profile}\n\nWhat are the critical gaps, and what is your match confidence (0.0 to 1.0)?"
        }
    ]

    print("--- First Turn: Initial Evaluation ---")
    try:
        response = openrouter_chat_with_reasoning(messages)
        response_message = response['choices'][0]['message']
        
        print("\n[Reasoning Trace]")
        print(response_message.get('reasoning_details', 'No reasoning trace provided.'))
        
        print("\n[Final Answer]")
        print(response_message.get('content'))
        
        # Preserve the assistant message with reasoning_details for the next turn
        messages.append({
            "role": "assistant",
            "content": response_message.get('content'),
            "reasoning_details": response_message.get('reasoning_details')
        })
        
        # Ask a follow up question
        messages.append({
            "role": "user", 
            "content": "Given these gaps, what specific 4-week upskilling pathway would you recommend to make them placement-ready?"
        })
        
        print("\n--- Second Turn: Upskilling Pathway ---")
        response2 = openrouter_chat_with_reasoning(messages)
        if 'choices' not in response2:
            print(f"DEBUG: No 'choices' in response2. response2={response2}")
        response_message2 = response2['choices'][0]['message']
        
        print("\n[Reasoning Trace]")
        print(response_message2.get('reasoning_details', 'No reasoning trace provided.'))
        
        print("\n[Final Answer]")
        print(response_message2.get('content'))
        
    except Exception as e:
        print(f"Error testing OpenRouter API: {e}")

if __name__ == "__main__":
    test_axs_talent_reasoning()
