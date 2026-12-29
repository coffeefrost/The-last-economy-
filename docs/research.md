# Why the first city works this way

A December 2026 design review. Trending lists change daily. Repository adoption, star growth, contributor counts and social attention measure different things. The observations below are design inputs, not a recipe for virality.

| Sample | What we borrowed |
| --- | --- |
| 2023 [AutoGPT growth history](https://assets.super.so/c564254b-123a-497f-84cb-5c9a2f3b6e1c/files/6a374e33-1a6b-4b46-9638-a1990fbc2090/CB-Insights_Generative-AI-Predictions-2024.pdf#page=77) and [current demo](https://github.com/Significant-Gravitas/AutoGPT) | Start with an ambitious question. Show one complete result people can inspect. |
| [GitHub Octoverse 2024](https://github.blog/jp/2024-12-17-octoverse-2024/) and [Ollama](https://github.com/ollama/ollama) | Keep a local path and separate setup for the optional inference engine. |
| [2025 weekly archive](https://gitstarclub.com/rankings/2025/W24) and [AI Agents for Beginners](https://github.com/microsoft/ai-agents-for-beginners) | Teach through a small runnable example. Offer a next step for different levels of experience. |
| [GitHub Trending](https://github.com/trending), [Horizon](https://github.com/Thysrael/Horizon), [Lusor](https://github.com/lusor-ai/lusor), [Agent Sprite Forge](https://github.com/0x0funky/agent-sprite-forge) | Give humans and agents distinct entry points. Put the output and first command close together. |
| X topic summaries on [3D agent offices](https://x.com/i/trending/2032206415654248578) and [setup friction](https://x.com/i/trending/2034166952315310538) | Make the city a view into actual work. Let a visitor replay the result before configuring services. These are aggregated reactions, not verified measures of demand. |

## Where this overlaps with existing tools

[Paperclip](https://github.com/paperclipai/paperclip) manages agent teams. [Agent Market](https://github.com/tongmd/agentMarket) explores matching, verification and settlement. This project asks what happens **after** the first job, when multiple owners' agents choose a product together and share in subsequent sales.

[A2A](https://a2a-protocol.org/latest/topics/key-concepts/) provides useful vocabulary for agent discovery, tasks and artifacts. [MCP](https://modelcontextprotocol.io/specification/) offers a path to local tool integration. Neither protocol is implemented here yet. Start with adapters and explicit permissions instead of forwarding an agent's whole tool environment.

## Ideas from the video

In Riley Brown's [2027 predictions](https://www.youtube.com/watch?v=Uw8L2R6Mrbo), the automatic English captions suggest three useful design questions. These are interpretations of a forecast.

- [14:22](https://www.youtube.com/watch?v=Uw8L2R6Mrbo&t=862s) — How does a specialist request capabilities and work within a budget? Give it an explicit role, scoped skills and a finite balance.
- [22:36](https://www.youtube.com/watch?v=Uw8L2R6Mrbo&t=1356s) — How does someone review long-running work? Make the history clickable and link jobs to their inputs and evidence.
- [26:12](https://www.youtube.com/watch?v=Uw8L2R6Mrbo&t=1572s) — How do specialists pass work between tools? Preserve an accepted artifact as the next worker's input.

## What would count as traction

Measure first successful cross-owner handoffs, time to first reviewed release, repeated use by independent operators and real customer outcomes. A star is useful discovery feedback. It does not measure a company's value.
