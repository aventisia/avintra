<h1 align="center">Avintra</h1>

<p align="center"><strong>Build, run and govern AI agents that do real work in enterprise workflows.</strong></p>

<p align="center">
  AI agents, deterministic workflows and desktop automation in one self-hostable platform,<br>
  with human approvals and a full trace on every run.
</p>

<p align="center">
  <a href="https://www.aventisia.com/avintra/">Website</a> ·
  <a href="https://docs.aventisia.com">Docs</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="deploy/docker/SELF-HOSTING.md">Self-host</a> ·
  <a href="https://avintra.aventisia.com/accounts/create-account">Try Avintra Cloud free</a> ·
  <a href="https://github.com/aventisia/avintra/discussions">Discussions</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Avintra Community License" src="https://img.shields.io/badge/license-Avintra%20Community%20(source--available)-blue"></a>
  <img alt=".NET 8" src="https://img.shields.io/badge/.NET-8-512BD4">
  <a href="https://github.com/aventisia/avintra/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/aventisia/avintra?style=social"></a>
</p>

<!-- Suggested: add a screenshot or short GIF of the Agent Builder canvas here, e.g. docs/assets/agent-builder.png -->

## Why Avintra

- **Agentic or deterministic, per process.** Let the model plan and route for conversational work, or keep a fixed workflow in control and call AI only where judgment is needed, for regulated processes.
- **Reaches legacy systems.** The Runner automates desktop and browser apps that have no API, next to 500+ app integrations and MCP tools.
- **Governed by default.** Human approval steps, a credential vault, role-based access, and a recorded trace of every run: trigger, model, outputs and approvals.
- **Your models, your infrastructure.** Bring your own keys (OpenAI, Anthropic, Google Gemini, OpenRouter, DeepInfra) or run local models with Ollama, and self-host on your own machines.
- **Pay for runtime, not seats.** On [Avintra Cloud](https://www.aventisia.com/pricing/), usage is billed by execution time, with unlimited users and agents. The Community edition is free to self-host.

## How Avintra compares
 
**Four kinds of AI work, one platform.** Most alternatives cover one or two kinds of AI work, and even the broadest leave gaps or split the work across separate products. Avintra covers all four:
 
- **Personal AI assistant**: works alongside people on documents, research and everyday tasks
- **Chat agents**: chat with customers and employees, and act
- **Voice agents**: hold spoken conversations, on calls and in apps
- **Workflow AI**: agentic and deterministic processes across systems, including interacting with legacy apps that have no API
 
| | Personal AI assistant | Chat agents | Voice agents | Workflow AI |
| --- | :---: | :---: | :---: | :---: |
| **Avintra** | ✅ Yes | ✅ Yes | ✅ Yes | ✅ Yes |
| n8n | ✅ Yes | ✅ Yes | ❌ No | 🟡 Partly |
| Zapier | ✅ Yes | ✅ Yes | ❌ No | 🟡 Partly |
| Power Automate | ❌ No | ❌ No | ❌ No | ✅ Yes |
| Microsoft Copilot | ✅ Yes | ✅ Yes | 🟡 Partly | ❌ No |
| UiPath | ✅ Yes | ✅ Yes | 🟡 Partly | ✅ Yes |
| Automation Anywhere | ❌ No | 🟡 Partly | 🟡 Partly | ✅ Yes |
| Claude Cowork | ✅ Yes | ❌ No | ❌ No | 🟡 Partly |
| Dify | ❌ No | ✅ Yes | 🟡 Partly | 🟡 Partly |
| Lyzr | ❌ No | ✅ Yes | ✅ Yes | ❌ No |
 
*Partly* means with limits or in preview. *No* means not offered, or only available through a separate product. Based on each vendor's documentation as of December 2026; check their current documentation. Notes for every rating and a page per platform: [aventisia.com/compare](https://www.aventisia.com/compare).
 
## What is Avintra?
 
Avintra is one platform for every kind of AI work in a business: a personal AI assistant for everyone, chat and voice agents, and workflow AI that runs real processes in finance, tax, HR, IT and operations. Agentic and deterministic work sit side by side, legacy apps with no API are automated through desktop and browser automation, and every run is recorded, so teams can trust what goes into production.
 
**Ways to work**
 
- **Personal AI assistant**: prompt anything you like, from research and drafting to analysing files, and let the assistant use your skills, tools and connected apps to get it done
- **Agentic workflows**: describe the goal and let the agent plan and act, writing and running code in a secure Python sandbox on the web
- **Deterministic workflows**: build fixed, predictable flows on the Agent Builder canvas, with triggers, nodes and paths, templates, sub-agents, loops and routers, and call AI only where judgment is needed
- **Chat and voice agents**: agents that talk with customers and employees, in chat or on calls, and take action
 
**Building blocks**
 
- **Skills**: package instructions and know-how as reusable skills, write your own, or add and import them from GitHub
- **Tools**: 1,150+ pre-built connectors, including Microsoft 365, Google Workspace, AWS, Azure, Twilio, SendGrid, HTTP and FTP, plus MCP tools, or add your own custom tool
- **AI models**: Text AI, speech-to-text and text-to-speech, with your own model providers (OpenAI, Anthropic, Google Gemini, OpenRouter, DeepInfra) or local models with Ollama
- **Knowledge bases** for retrieval over your own documents
- **Triggers**: schedules, webhooks, email and messages
- **Desktop and browser automation** (RPA) through the Runner on your own machines, for legacy apps that have no API
 
**Running in production**
 
- **Human approvals** at any step, before an agent acts
- **Orchestrator**: machines, queues, triggers, executions, a credential vault and a config store
- **Run history** for every execution and job, with usage tracking

## Quick start

### Self-host on your own server

Run Avintra with Docker on one Linux server (Ubuntu, Debian or the Red Hat family), behind nginx with HTTPS. Follow the step-by-step guide: **[Self-host Avintra with Docker](deploy/docker/SELF-HOSTING.md)**.

### Run from source

For development. Requirements: .NET 8 SDK, Node.js 22+ with npm, Python 3.12.

```bash
git clone https://github.com/aventisia/avintra.git
cd avintra
./scripts/initial-setup.sh   # once; initial-setup.ps1 on Windows
dekit up                     # start every service
```

Then open the Accounts app at http://localhost:3001 and sign in. Setup details: [DEVELOPMENT.md](DEVELOPMENT.md). Product docs: https://docs.aventisia.com

The Desktop App and Runner run on Windows 10 and 11, macOS and Linux (x64). Desktop and browser automation, and the desktop Excel and Word nodes, need Windows.

## Use cases

| Area | Example workflow |
| --- | --- |
| Finance | Invoice extraction, three-way matching, approval routing |
| HR | Employee onboarding across HRIS, IT and payroll |
| IT | Ticket triage, access requests, incident summaries |
| Operations | Vendor onboarding, document review, reporting |

## Community vs. Enterprise

| | Community | Enterprise |
| --- | :---: | :---: |
| Agent Builder and Orchestrator | ✅ | ✅ |
| App integrations, AI nodes, knowledge bases | ✅ | ✅ |
| [Self-hosting](deploy/docker/SELF-HOSTING.md) | ✅ | ✅ |
| Spaces | 1 | Multiple |
| Run history retention | 1 day | 365 days (unlimited with a Commercial License) |
| Custom branding | ❌ | When enabled for your license |
| SSO with Microsoft Entra ID | ❌ | When enabled for your license |
| Full audit logs and governance | Basic | ✅ |
| Multi-tenancy | ❌ | With a Commercial License |
| Support | Community | Dedicated, with SLA |


[Talk to us about Enterprise](https://aventisia.com/contact/)

## License

Avintra is licensed under the [Avintra Community License](LICENSE): Apache 2.0 with additional conditions.

- ✅ Free to self-host and modify for your organisation's internal use
- ✅ Free to use for consulting, implementation and support work for clients
- 💼 A **Commercial License** lets you host Avintra to deliver your own solutions to your customers, charge for those solutions, and white-label them
- ❌ Without one, you may not host Avintra for third parties or sell it, and you may not remove or modify the Avintra logo and copyright notices in the frontend
- 🚫 Not allowed under any license: selling, reselling, sublicensing or renting Avintra itself; offering it under any name as a standalone or competing AI, agent or automation platform; reselling or sharing license keys; distributing the Enterprise files; or distributing the code for a fee
- 🔒 Enterprise features live in files marked `.ee` (`Name.ee.ts`, `Name.ee.cs`, `name_ee.py`) and are covered by the [Avintra Enterprise License](LICENSE_EE.md). They need a valid license key, as set out in that license, and the key check may not be bypassed.

For a Commercial License, see [Enterprise](https://aventisia.com/contact/) or email [contact@aventisia.com](mailto:contact@aventisia.com).

## Contributing

We welcome contributions of every size. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/aventisia/avintra/issues?q=is%3Aopen+label%3A%22good+first+issue%22). First-time contributors sign our [CLA](CLA.md) by commenting on their pull request.

## Community

- [GitHub Discussions](https://github.com/aventisia/avintra/discussions) for ideas and RFCs
- Follow [Aventisia on LinkedIn](https://www.linkedin.com/company/aventisia)

## Security

Please don't open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).

## Telemetry

The Community edition sends nothing to Aventisia. Registered Enterprise and Commercial deployments check their license at startup and daily, and report usage counts (platform version, jobs run, execution time, users, published agents). No workflow content, data or credentials are sent.
