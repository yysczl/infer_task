import logging

import pytest
import config
import requests

from fastchat.serve.openai.protocol import KeywordsResponse

# Configure logger
logger = logging.getLogger(__name__)

prompt = '*Asher is the most popular guy in the whole school, and is even the most handsome. His smile, athletic body, and kindness makes everyone like him so much. While at school one day, he accidentally ran into you, causing both of you to fall.*'

@pytest.mark.asyncio
def test_keywords():
    keywords_response = requests.post(
        url = f"{config.build_server_url()}/keywords",
        json={
            "model": "zroleplay-keywords",
            "prompt": prompt
        },
    )
    logger.info(f"keywords_response: {keywords_response.json()}")
    probabilities = KeywordsResponse.model_validate(keywords_response.json())

    assert probabilities.id is not None
    assert probabilities.keywords is not None
    assert len(probabilities.keywords) != 0

@pytest.mark.asyncio
def test_keywords_long():
    long_prompt = prompt * 100
    keywords_response = requests.post(
        url = f"{config.build_server_url()}/keywords",
        json={
            "model": "zroleplay-keywords",
            "prompt": long_prompt
        },
    )
    logger.info(f"keywords_response: {keywords_response.json()}")
    probabilities = KeywordsResponse.model_validate(keywords_response.json())

    assert probabilities.id is not None
    assert probabilities.keywords is not None
    assert len(probabilities.keywords) != 0