---
title: Quote Audit AI
colorFrom: blue
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Why do we win or lose quotes? A grounded AI chat over an audit
---

# Quote Audit: Ask the audit

A recruitment home assignment: 16 sales beliefs about why quotes are lost, tested against a quote export, with a chat
that answers in plain words and an Explore page that reads a sentence into filters.

**All data is dummy data made up for the assignment.** Every company, ship and number in it is invented.

- Code, method and how to run it yourself: https://github.com/sjakubiaksvj/MacGregor-AI
- The model (Groq `gpt-oss-120b`) never produces a number: it calls tools over the findings, and code checks every
  answer before it is shown. Questions are limited per visitor and per day.

This Space runs commit `__GIT_REF__` of that repository (`deploy/huggingface/deploy.py`).
