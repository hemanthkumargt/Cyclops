"""
Cyclops Code-Fix Mode.

A multi-agent (PM / Dev / QA) LangGraph pipeline that diagnoses a buggy
Python snippet, writes a fix grounded in the real environment, and *executes*
the fix in a sandbox before showing it to the user. Added alongside the
existing quick-answer mode; nothing in the original Cyclops backend is modified.
"""
