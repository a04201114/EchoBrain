"""Nano Banana with in-memory input validation and short-lived user-bound controls."""

import asyncio
from contextlib import ExitStack
from dataclasses import dataclass, replace
from functools import partial
from io import BytesIO
from time import monotonic

import nextcord as nc
from nextcord.ext import commands

from ..i18n import localized, option, personal, slash
from ..lifecycle import managed
from ..ui.forms import Form, button, select
from ..ui.theme import BRAND, ERROR, display

RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4")
FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_BYTES = 8 * 1024 * 1024


def validate(data, mime):
    from PIL import Image

    if mime not in FORMATS or not 0 < len(data) <= MAX_BYTES:
        raise ValueError
    with Image.open(BytesIO(data), formats=[FORMATS[mime]]) as im:
        if im.width * im.height > 20_000_000 or getattr(im, "is_animated", False):
            raise ValueError
        im.verify()


@dataclass(frozen=True)
class Request:
    prompt: str
    ratio: str
    attachment: nc.Attachment | None = None
    version: int = 1


async def generate(settings, req):
    from google import genai
    from google.genai import types

    if not req.prompt.strip() or len(req.prompt) > 1500 or req.ratio not in RATIOS:
        raise ValueError
    contents = [req.prompt]
    if a := req.attachment:
        if a.content_type not in FORMATS or not 0 < a.size <= MAX_BYTES:
            raise ValueError
        data = await a.read()
        if len(data) != a.size:
            raise ValueError
        await asyncio.to_thread(validate, data, a.content_type)
        contents.append(types.Part.from_bytes(data=data, mime_type=a.content_type))
    client = genai.Client(
        api_key=settings.gemini_key,
        vertexai=False,
        http_options=types.HttpOptions(
            timeout=110000, retry_options=types.HttpRetryOptions(attempts=1)
        ),
    )
    try:
        response = await client.aio.models.generate_content(
            model=settings.image_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=req.ratio),
            ),
        )
        images = []
        for part in response.parts or []:
            blob = part.inline_data
            if blob and blob.data and blob.mime_type in FORMATS:
                await asyncio.to_thread(validate, blob.data, blob.mime_type)
                images.append((blob.data, FORMATS[blob.mime_type].lower()))
                if len(images) == 4:
                    break
        if not images or sum(len(data) for data, _ in images) > MAX_BYTES:
            raise ValueError
        return images
    finally:
        try:
            await client.aio.aclose()
        finally:
            await asyncio.to_thread(client.close)


class Controls(nc.ui.View):
    def __init__(self, cog, ix, req, t, url):
        super().__init__(timeout=600)
        self.cog, self.req, self.t = cog, req, t
        self.owner = (ix.user.id, ix.guild_id, ix.channel.id)
        button(self, "variant", t("variant"), self.click, module="img")
        button(self, "rewrite", t("rewrite"), self.click, module="img")
        self.add_item(nc.ui.Button(label=t("original"), url=url, row=0))
        select(self, "ratio", t("ratio"), RATIOS, self.click, module="img")

    async def click(self, action, ix, prompt=None):
        if self.is_finished() or self.owner != (ix.user.id, ix.guild_id, ix.channel.id):
            return await ix.response.send_message(self.t("denied"), ephemeral=True)
        if action == "rewrite":
            return await ix.response.send_modal(
                Form(
                    self.t("rewrite"),
                    partial(self.click, "submit"),
                    (self.t("prompt"), 1500, self.req.prompt),
                    module="img",
                    action="rewrite",
                )
            )
        ratio = ix.data["values"][0] if action == "ratio" else self.req.ratio
        await self.cog.run(
            ix,
            replace(
                self.req,
                ratio=ratio,
                prompt=prompt or self.req.prompt,
                version=self.req.version + 1,
            ),
        )


class Image(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @slash("image")
    async def image(self, ix: nc.Interaction):
        pass

    @image.subcommand(**localized("generate"))
    async def create(
        self,
        ix: nc.Interaction,
        prompt: str = option("prompt", max_length=1500),
        ratio: str = option("ratio", choices=list(RATIOS), default="1:1", required=False),
    ):
        await self.run(ix, Request(prompt, ratio))

    @image.subcommand(**localized("edit"))
    async def edit(
        self,
        ix: nc.Interaction,
        prompt: str = option("prompt", max_length=1500),
        attachment: nc.Attachment = option("attachment"),
        ratio: str = option("ratio", choices=list(RATIOS), default="1:1", required=False),
    ):
        await self.run(ix, Request(prompt, ratio, attachment))

    @managed
    async def run(self, ix, req):
        t = await personal(self.bot, ix)
        if not ix.guild_id:
            return await ix.response.send_message(t("denied"), ephemeral=True)
        await ix.response.send_message(embed=nc.Embed(description=t("drawing"), colour=BRAND))
        start = monotonic()
        try:
            placeholder = await ix.original_message()
            async with asyncio.timeout(120):
                images = await generate(self.bot.settings, req)
            embeds = []
            with ExitStack() as stack:
                files = []
                for i, (data, ext) in enumerate(images):
                    name = f"image-{i + 1}.{ext}"
                    files.append(stack.enter_context(nc.File(BytesIO(data), filename=name)))
                    card = nc.Embed(url=placeholder.jump_url, colour=BRAND)
                    card.set_image(url="attachment://" + name)
                    embeds.append(card)
                first = embeds[0]
                first.title = display(req.prompt, 125)
                for key, value in (
                    ("ratio", req.ratio),
                    ("elapsed", f"{monotonic() - start:.1f} s"),
                    ("version", req.version),
                ):
                    first.add_field(name=t(key), value=str(value))
                result = await ix.edit_original_message(embeds=embeds, files=files)
            await ix.edit_original_message(
                view=Controls(self, ix, req, t, result.attachments[0].url)
            )
        except Exception as error:
            await ix.edit_original_message(
                embed=nc.Embed(
                    description=t("invalid_image" if isinstance(error, ValueError) else "failed"),
                    colour=ERROR,
                ),
                attachments=[],
                view=None,
            )
