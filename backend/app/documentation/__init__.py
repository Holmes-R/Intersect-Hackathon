"""Public field guides. Content is bundled with the API, without tenant records."""
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StrictBool

from ..db import connect

router = APIRouter(prefix="/api/v1/docs", tags=["Help Center"])
VERSION = {"version": "1.1", "updated": "2026-12-29"}
Language = Literal["en", "ta"]


def catalog(lang: Language):
    pages = []
    index = 1 if lang == "en" else 2
    lines = iter(Path(__file__).with_name("content.txt").read_text(encoding="utf8").splitlines())
    for line in lines:
        key, en, ta = line.split("|")
        title = en if index == 1 else ta
        if key.startswith("# "):
            slug = key[2:]
            sections = []
            pages.append(dict(slug=slug, title=title, sections=sections))
        else:
            text = next(lines).split("|")[index - 1]
            sections.append(dict(key=f"{slug}.{key}", id=key, title=title, description=text,
                                 documentation_url=f"/docs/{slug}#{key}"))
    return pages


guides = {lang: catalog(lang) for lang in ("en", "ta")}


@router.get("")
def overview(lang: Language = "en"):
    return {**VERSION, "lang": lang, "pages": guides[lang]}


@router.get("/navigation")
def navigation(lang: Language = "en"):
    return [{"slug": p["slug"], "title": p["title"]} for p in guides[lang]]


@router.get("/version")
def version():
    return VERSION


@router.get("/pages/{slug}")
def page(slug: str, lang: Language = "en"):
    for item in guides[lang]:
        if item["slug"] == slug:
            return item
    raise HTTPException(404, "Unknown guide")


@router.get("/features/{key}")
def feature(key: str, lang: Language = "en"):
    for guide in guides[lang]:
        for section in guide["sections"]:
            if section["key"] == key:
                return section
    raise HTTPException(404, "Unknown help topic")


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=100), lang: Language = "en"):
    words = q.casefold().split()
    if not words:
        raise HTTPException(422, "Enter a search term")
    return [section for guide in guides[lang] for section in guide["sections"]
            if all(word in " ".join([guide["title"], section["title"], section["description"],
                                     section["key"]]).casefold() for word in words)]


@router.get("/faqs")
def faqs(lang: Language = "en"):
    return page("faq", lang)["sections"]


class Vote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str
    helpful: StrictBool
    lang: Language = "en"


@router.post("/feedback", status_code=201)
def feedback(vote: Vote):
    page(vote.slug, vote.lang)
    with closing(connect()) as db, db:
        db.execute("INSERT INTO docs_feedback (slug, lang, helpful) VALUES (?, ?, ?) "
                   "ON CONFLICT(slug, lang, helpful) DO UPDATE SET votes = votes + 1",
                   (vote.slug, vote.lang, vote.helpful))
    return {"saved": True}
