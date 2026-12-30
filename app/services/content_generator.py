"""Helpful outreach draft generator with transparent disclosure enforcement."""

from __future__ import annotations

import json
import urllib.request

from app.config import Settings


class DraftGenerator:
    """Generates value-first discussion replies via optional HTTP LLM API or local templates."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate_reply(
        self,
        *,
        product_name: str,
        product_summary: str,
        product_url: str,
        post_title: str,
        post_body: str,
        matched_keywords: list[str],
        intent_label: str,
    ) -> str:
        if self.settings.llm_api_url and self.settings.llm_api_key:
            try:
                return self._call_llm_api(
                    product_name=product_name,
                    product_summary=product_summary,
                    product_url=product_url,
                    post_title=post_title,
                    post_body=post_body,
                    matched_keywords=matched_keywords,
                )
            except Exception:
                pass

        return self._generate_local_reply(
            product_name=product_name,
            product_summary=product_summary,
            product_url=product_url,
            post_title=post_title,
            matched_keywords=matched_keywords,
            intent_label=intent_label,
        )

    def _call_llm_api(
        self,
        *,
        product_name: str,
        product_summary: str,
        product_url: str,
        post_title: str,
        post_body: str,
        matched_keywords: list[str],
    ) -> str:
        prompt = (
            "Write a concise, genuinely helpful Reddit reply (under 140 words) addressing the user's question first. "
            "Include clear disclosure if mentioning the product. Avoid hype or salesy phrasing.\n\n"
            f"Post title: {post_title}\n"
            f"Post body: {post_body}\n"
            f"Relevant topics: {', '.join(matched_keywords) or 'general workflow'}\n"
            f"Product: {product_name} - {product_summary}\n"
            f"URL: {product_url}\n"
        )
        body = json.dumps(
            {
                "model": self.settings.llm_model or "default-model",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.4,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.settings.llm_api_url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        text = str(payload["choices"][0]["message"]["content"]).strip()
        return ensure_disclosure(text, product_name)

    def _generate_local_reply(
        self,
        *,
        product_name: str,
        product_summary: str,
        product_url: str,
        post_title: str,
        matched_keywords: list[str],
        intent_label: str,
    ) -> str:
        topic_focus = ", ".join(matched_keywords[:3]) if matched_keywords else "this workflow"
        opening = (
            f"On '{post_title}', a practical first step is mapping out the exact bottleneck around {topic_focus} "
            "before automating the repetitive handoffs."
        )
        advice = (
            "What usually works best is separating trigger collection, validation/review rules, and delivery "
            "so you can monitor quality without risking noisy outputs."
        )
        if intent_label in {"high_intent_problem", "solution_seeking"}:
            url_part = f" ({product_url})" if product_url else ""
            disclosure = (
                f"Full disclosure: I work on {product_name}{url_part}, which helps with {product_summary.rstrip('.')}. "
                "Happy to share how we'd structure the workflow even if you build it in-house."
            )
        else:
            disclosure = (
                f"Full disclosure: I'm part of the team building {product_name}. "
                "If it helps, feel free to share what stack you're using and I can suggest a clean setup."
            )
        return f"{opening}\n\n{advice}\n\n{disclosure}"


def ensure_disclosure(reply_text: str, product_name: str) -> str:
    lowered = reply_text.lower()
    if "disclosure" in lowered or "i work on" in lowered or "i build" in lowered or "my team" in lowered:
        return reply_text
    return f"{reply_text.rstrip()}\n\n(Disclosure: I'm affiliated with {product_name}.)"
