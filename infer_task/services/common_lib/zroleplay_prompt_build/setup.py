#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from setuptools import find_packages, setup

setup(
    name="zroleplay_prompt_build",
    version="1.0.0",
    packages=find_packages(),
    include_package_data=True,
    zip_safe=False,
    package_data={"zroleplay_prompt_build": []},
    exclude_package_data={
        "": [".git", "*.pyc"]
    }
)
