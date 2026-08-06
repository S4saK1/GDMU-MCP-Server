# 08 - MCP

## 1. MCP server

The repository root ships an MCP server (`gdmu_mcp/server.py`) exposing
course/grade/exam/graduation tools for the 正方 V-9.0 教务系统.

## 2. ADE MCP surface

ADE exposes copilot/planner/simulation capabilities through the same
contracts, so MCP clients can query academic decisions with natural
language.

## 3. Session model

`StudentSession` ties a student hash to a frozen context hash; any
context change invalidates the session (ADR-0031).
