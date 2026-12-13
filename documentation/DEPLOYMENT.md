# Deployment

## Primary target: your Windows computer

The application runs entirely locally: Streamlit on `localhost:8501`, Ollama on `localhost:11434`,
ChromaDB in `database/`. Use `start_app.bat` / `scripts\run_app.ps1`. Nothing is exposed to the network.

For a small team on a trusted LAN you could start Streamlit with `--server.address 0.0.0.0`, but the app
has **no authentication**; do not do this without adding access control.

## Is there a genuinely free public deployment?

Investigation summary (free hosting is not the same as free AI inference):

| Option | Free without billing? | Can it run the local LLM? | Verdict |
|---|---|---|---|
| **Streamlit Community Cloud** | Yes | No - cannot run Ollama; small memory limits | Would only work in evidence-summary mode, and uploaded documents would live on a third-party service. Not recommended. |
| **Hugging Face Spaces (free CPU tier)** | Yes (no card for the basic CPU tier at the time of writing - verify current terms) | Technically possible with a Docker Space running Ollama + a 3B model on 2 vCPUs, but very slow, storage is ephemeral, and public Spaces expose data | Only for a synthetic-data demo; not for real RFIs. |
| **GitHub Pages** | Yes | No (static files only) | Suitable for documentation only. |
| Google Cloud Run / Vertex AI / AWS / Azure | Require a billing account | - | **Excluded** by project rules. |
| "Always free" VM tiers (e.g. Oracle Cloud) | Require a credit card at sign-up | Yes | **Excluded** - a payment method is required. |
| Hosted LLM APIs (OpenAI, Anthropic, Gemini, Ollama cloud) | Paid / metered | - | **Excluded** - the app refuses them. |

**Conclusion:** there is no free public option that both runs the local model reliably and keeps
engineering documents private. The repository is designed to be published on GitHub **without** deploying
any inference backend; each user runs the app locally. The app never silently switches to a paid API or
external model provider.
