# ForgeAI -- The Agent That Builds Agents

## Project Overview

ForgeAI is a system that creates AI assistants from a short description
and a folder of documents.

Instead of building each chatbot manually, a user describes what they
need and provides the relevant files. ForgeAI then creates an assistant,
tests it, improves it and makes it available to use.

## How It Works

1.  **Input:** The user provides a short project brief and documents.
2.  **Intake:** ForgeAI understands the request and asks up to five
    clarifying questions.
3.  **Document analysis:** It checks what the documents can and cannot
    answer.
4.  **Agent generation:** It creates the assistant's instructions,
    retrieval settings, tools and response format.
5.  **Test generation:** It creates at least 20 test cases from the
    documents.
6.  **Evaluation:** It checks whether the assistant gives correct,
    supported answers and refuses unsupported questions.
7.  **Optimization:** It identifies failures and applies targeted fixes,
    for up to three iterations.
8.  **Delivery:** It provides the working assistant, its configuration,
    test results and a report of remaining issues.

## Technology Stack

  Component                  Technology
  -------------------------- --------------------------------
  Programming language       Python
  API and backend            FastAPI
  Orchestration              Custom Python workflow
  Language models            Cloud API with Ollama fallback
  Embeddings                 Sentence Transformers
  Vector database            ChromaDB
  Data and run tracking      SQLite
  Configuration validation   Pydantic

## Main Modules

-   **Intake:** Understands the user's request and creates requirements.
-   **Document processing:** Reads files, splits their content and
    indexes them.
-   **Groundability check:** Identifies which requested topics have
    document support.
-   **Agent generator:** Creates a configuration for the new assistant.
-   **Evaluation:** Generates tests and scores the assistant's answers.
-   **Optimizer:** Diagnoses failures and makes focused improvements.
-   **Runtime:** Loads generated configurations so users can chat with
    the assistants.
-   **Tool registry:** Provides approved tools, such as CSV lookup,
    calculator, weather and current date.

## Project Architecture

ForgeAI uses a shared application and runtime. Each generated assistant
is described by a validated configuration rather than newly generated
executable code.

The backend coordinates the workflow. ChromaDB stores document
embeddings, SQLite tracks runs, and files store generated
configurations, tests, logs and reports.

## Interface

The project uses FastAPI to provide endpoints for:

-   Creating a ForgeAI run
-   Uploading documents
-   Answering clarification questions
-   Starting and monitoring a run
-   Viewing generated files and evaluation reports
-   Chatting with a generated assistant

Long-running factory jobs will run in a background worker. The API can
stream progress updates to the interface.

## Demonstrations

The project will include two complete examples:

1.  **HR assistant:** Answers employee questions using HR policy
    documents.
2.  **Procurement assistant:** Uses a parts catalogue and supplier
    documents to answer procurement questions.

Each demonstration will include its requirements, agent configuration,
generated tests, optimization logs and final scorecard.

## Key Requirements

-   Work with briefs and documents that were not used during
    development.
-   Generate at least 20 test cases.
-   Use only tools that are relevant to the requested assistant.
-   Apply no more than three optimization iterations.
-   Record every change and its effect on the evaluation score.
-   Report remaining failures honestly.
-   Provide a generic runtime that can load different generated
    assistants.

## Initial Development Plan

1.  Set up the FastAPI project and model providers.
2.  Build document processing and ChromaDB indexing.
3.  Implement intake, groundability checks and agent generation.
4.  Build the evaluation and scoring system.
5.  Add failure diagnosis and the optimization loop.
6.  Connect the API, background worker and chat runtime.
7.  Complete both demonstrations and test ForgeAI with an unseen brief.

## Goal

Build a reliable system that can turn a brief and a folder of documents
into a working, tested AI assistant---with clear evidence of what it can
do and where it still has limitations.
