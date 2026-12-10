"""Send one short message to Claude and print the reply.

Run from the project root:  python agent/hello_llm.py
"""

import os
import sys

import anthropic
from dotenv import load_dotenv


def main() -> None:
    load_dotenv()  # reads .env from the current folder into environment variables

    api_key = os.getenv("ANTHROPIC_API_KEY")
    model = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")

    if not api_key:
        print("Error: ANTHROPIC_API_KEY is not set.")
        print("Copy .env.example to .env and paste your key after 'ANTHROPIC_API_KEY='.")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    try:
        response = client.messages.create(
            model=model,
            max_tokens=100,
            messages=[{"role": "user", "content": "Say hello to sophiAI in one short sentence."}],
        )
    except anthropic.APIError as error:
        print(f"Error: the Anthropic API call failed: {error}")
        sys.exit(1)

    print(f"Model: {model}")
    print(f"Reply: {response.content[0].text}")


if __name__ == "__main__":
    main()
