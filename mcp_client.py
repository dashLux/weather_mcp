import asyncio
import os
import sys
import shlex
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import AnyMessage, add_messages
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import tools_condition, ToolNode
from typing import Annotated, List
from typing_extensions import TypedDict

from langchain_anthropic import ChatAnthropic
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

# Multiserver configuration dictionary
# This dictionary defines all mcp server the client will connect to
server_configs = {
    "weather":{
        "command": sys.executable,
         "args": ["weather_server.py"],
         "transport":"stdio",
    },
    "tasks": {
        "command": sys.executable,
        "args": ["task_server.py"],
        "transport": "stdio"
    }
}

# MCP server launch config
# server_params = StdioServerParameters(
#     command=sys.executable,
#     args=["weather_server.py"]
# )

# LangGraph state definition
class State(TypedDict):
    messages: Annotated[List[AnyMessage], add_messages]

async def create_graph(tools: list):
    
    # LLM configuration 
    llm = ChatAnthropic(model="claude-sonnet-5", api_key=os.environ["ANTHROPIC_API_KEY"])
    llm_with_tools = llm.bind_tools(tools)

     # Prompt template with user/assistant chat only
    prompt_template = ChatPromptTemplate.from_messages([
        ("system", "You are a helpful assistant. You have access to tools for checking the weather and managing a to-do list. Use the tools when necessary based on the user's request."),
        MessagesPlaceholder("messages")
    ])

    chat_llm = prompt_template | llm_with_tools

    # Define chat node
    def chat_node(state: State) -> State:
        response = chat_llm.invoke({"messages": state["messages"]})
        return {"messages": [response]}

    # Build LangGraph with tool routing
    graph = StateGraph(State)
    graph.add_node("chat_node", chat_node)
    graph.add_node("tool_node", ToolNode(tools=tools))
    graph.add_edge(START, "chat_node")
    graph.add_conditional_edges("chat_node", tools_condition, {
        "tools": "tool_node",
        "__end__": END
    })
    graph.add_edge("tool_node", "chat_node")

    return graph.compile(checkpointer=MemorySaver())


async def main():

    # Instantiate the client which will manage the server subprocesses internally
    client = MultiServerMCPClient(server_configs)
    
    # Get a single, unified list of tools from all connected servers
    all_tools = await client.get_tools()

    # Create the LangGraph agent with the aggregated list of tools
    agent = await create_graph(all_tools)
    
    print("MCP Agent is ready (connected to Weather and Task servers).")
    # Update the instructions for the user
    print("Type a question, or use one of the following commands:")
    print("  /prompts                                       - to list available prompts")
    print("  /prompt <server_name> <prompt_name> \"args\"   - to run a specific prompt") 

    while True:
        # This variable will hold the final message to be sent to the agent
        message_to_agent = ""
        
        user_input = input("\nYou: ").strip()
        if user_input.lower() in {"exit", "quit", "q"}:
            break

        # --- Command Handling Logic ---
        if user_input.lower() == "/prompts":
            await list_all_prompts(client, server_configs)
            continue # Command is done, loop back for next input

        elif user_input.startswith("/prompt"):
            
            # The function returns the prompt text or None.
            prompt_text = await handle_prompt_invocation(client, user_input)
            if prompt_text:
                message_to_agent = prompt_text
            else:
                # If prompt fetching failed, loop back for next input
                continue
        
        else:
            # For a normal chat message, the message is just the user's input
            message_to_agent = user_input

        # --- Final agent invocation ---
        
        if message_to_agent:
            try:
                response = await agent.ainvoke(
                    {"messages": [("user", message_to_agent)]},
                    config={"configurable": {"thread_id": "multi-server-session"}}
                )
                print("AI:", response["messages"][-1].content)
            except Exception as e:
                print("Error:", e)

                # # --- Command Handling Logic ---
                # if user_input.lower() == "/prompts":
                #     await list_prompts(session)
                #     continue # Command is done, loop back for next input

                # elif user_input.startswith("/prompt"):
                #     # The handle_prompt function now returns the prompt text or None
                #     prompt_text = await handle_prompt(session, user_input)
                #     if prompt_text:
                #         message_to_agent = prompt_text
                #     else:
                #         # If prompt fetching failed, loop back for next input
                #         continue
                
                # else:
                #     # For a normal chat message, the message is just the user's input
                #     message_to_agent = user_input

                # # Final agent invocation
                # # All paths (regular chat or successful prompt) now lead to this single block
                # if message_to_agent:
                #     try:
                #         # LangGraph expects a list of messages
                #         response = await agent.ainvoke(
                #             {"messages": [("user", message_to_agent)]},
                #             config={"configurable": {"thread_id": "weather-session"}}
                #         )
                #         print("AI:", response["messages"][-1].content)
                #     except Exception as e:
                #         print("Error:", e)


async def list_prompts(session):
    """
    Fetches the list of available prompts from the connected server
    and prints them in a user-friendly format.
    """
    try:
        prompt_response = await session.list_prompts()

        if not prompt_response or not prompt_response.prompts:
            print("\nNo prompts were found on the server.")
            return

        print("\nAvailable Prompts and Their Arguments:")
        print("---------------------------------------")
        for p in prompt_response.prompts:
            print(f"Prompt: {p.name}")
            if p.arguments:
                arg_list = [f"<{arg.name}>" for arg in p.arguments]
                print(f"  Arguments: {' '.join(arg_list)}")
            else:
                print("  Arguments: None")
        
        print("\nUsage: /prompt <prompt_name> \"arg1\" \"arg2\" ...")
        print("---------------------------------------")

    except Exception as e:
        print(f"Error fetching prompts: {e}")

async def list_all_prompts(client: MultiServerMCPClient, server_configs: dict):
    print("\nAvailable Prompts from all servers:")
    print("-----------------------------------")

    any_prompts_found = False

    # Iterate through the names of the servers defined in server_configs
    for server_name in server_configs.keys():
        try:
            # Open a session for a specific server to interact with its prompts
            async with client.session(server_name) as session:
                prompt_response = await session.list_prompts()

                if prompt_response and prompt_response.prompts:
                    any_prompts_found = True
                    print(f"\n--- Server: '{server_name}' ---")
                    for p in prompt_response.prompts:
                        print(f"  Prompt: {p.name}")
                        if p.arguments:
                            arg_list = [f"{arg.name}" for arg in p.arguments]
                            print(f"    Arguments: {', '.join(arg_list)}")
                        else:
                            print("    Arguments: None")
        except Exception as e:
            print(f"\nCould not fetch prompts from server '{server_name}': {e}")
    
    print("\nUse: /prompt <server_name> <prompt_name> \"arg1\" \"arg2\" ...")
    print("-----------------------------------")
    if not any_prompts_found:
        print("\nNo prompts were found on any connected servers.")


# async def handle_prompt(session, command: str) -> str | None:
#     """
#     Parses a user command to invoke a specific prompt from the server,
#     then returns the generated prompt text.
#     """
#     try:
#         parts = shlex.split(command.strip())
#         if len(parts) < 2:
#             print("\nUsage: /prompt <prompt_name> \"arg1\" \"arg2\" ...")
#             return None

#         prompt_name = parts[1]
#         user_args = parts[2:]

#         # Get available prompts from the server to validate against
#         prompt_def_response = await session.list_prompts()
#         if not prompt_def_response or not prompt_def_response.prompts:
#             print("\nError: Could not retrieve any prompts from the server.")
#             return None
        
#         # Find the specific prompt definition the user is asking for
#         prompt_def = next((p for p in prompt_def_response.prompts if p.name == prompt_name), None)

#         if not prompt_def:
#             print(f"\nError: Prompt '{prompt_name}' not found on the server.")
#             return None

#         # Check if the number of user-provided arguments matches what the prompt expects
#         if len(user_args) != len(prompt_def.arguments):
#             expected_args = [arg.name for arg in prompt_def.arguments]
#             print(f"\nError: Invalid number of arguments for prompt '{prompt_name}'.")
#             print(f"Expected {len(expected_args)} arguments: {', '.join(expected_args)}")
#             return None
        
#         # Build the argument dictionary
#         arg_dict = {arg.name: val for arg, val in zip(prompt_def.arguments, user_args)}

#         # Fetch the prompt from the server using the validated name and arguments
#         prompt_response = await session.get_prompt(prompt_name, arg_dict)
        
#         # Extract the text content from the response
#         prompt_text = prompt_response.messages[0].content.text

#         print("\n--- Prompt loaded successfully. Preparing to execute... ---")
#         # Return the fetched text to be used by the agent
#         return prompt_text

#     except Exception as e:
#         print(f"\nAn error occurred during prompt invocation: {e}")
#         return None

async def handle_prompt_invocation(client:MultiServerMCPClient, command:str) -> str | None:
    try:
        parts = shlex.split(command.strip())

        # Command should be: /prompt <server_name><prompt_name> [args...]
        if len(parts) < 3:
            print("\nUsage: /prompt <server_name> <prompt_name> \"arg1\" \"arg2\" ...")
            return None

        server_name = parts[1]
        prompt_name = parts[2]
        user_args = parts[3:]

        # Validate prompt and arguments against specific server
        prompt_def = None
        async with client.session(server_name) as session:
            all_prompts_resp = await session.list_prompts()
            if all_prompts_resp and all_prompts_resp.prompts:
                # Find the matching prompt definition
                prompt_def = next((p for p in all_prompts_resp.prompts if p.name == prompt_name), None)
        
        if not prompt_def:
            print(f"\nError: Prompt '{prompt_name}' not found on server '{server_name}'.")
            return None

        # Check if argument length matches with what prompt expects
        if len(user_args) != len(prompt_def.arguments):
            expected_args = [arg.name for arg in prompt_def.arguments]
            print(f"\nError: Invalid number of arguments for prompt '{prompt_name}'.")
            print(f"Expected {len(expected_args)} arguments: {', '.join(expected_args)}")
            return
        
         # --- Fetch and execute the prompt ---
        arg_dict = {arg.name: val for arg, val in zip(prompt_def.arguments, user_args)}

        # Use the client's get_prompt method, specifying server, prompt, and args
        prompt_messages = await client.get_prompt(
            server_name=server_name, 
            prompt_name=prompt_name, 
            arguments=arg_dict
        )

        # The prompt text is the content of the first message returned
        prompt_text = prompt_messages[0].content

        print("\n--- Prompt loaded successfully. Preparing to execute... ---")
        
        # Return the fetched text instead of calling the agent
        return prompt_text

    except Exception as e:
        print(f"\nAn error occurred during prompt invocation: {e}")



if __name__ == "__main__":
    asyncio.run(main())


