import pytest

from packages.core.translate import TranslateService, looks_persian


def test_looks_persian():
    assert looks_persian("هزینه بازسازی")
    assert not looks_persian("house rebuild cost")


@pytest.mark.asyncio
async def test_ensure_english_uses_provided_value():
    service = TranslateService()
    result = await service.ensure_english_keyword("خانه", "house")
    assert result["text"] == "house"
    assert result["provider"] == "user_provided"


@pytest.mark.asyncio
async def test_one_api_microsoft_translate_smoke():
    service = TranslateService()
    result = await service.translate("هزینه باز سازی خانه", source="fa", target="en")
    assert result["provider"] == "one_api_microsoft"
    assert result["text"]
    assert not looks_persian(result["text"])
