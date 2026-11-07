IDEAS = {
    "type": "object",
    "required": ["ideas", "best"],
    "properties": {
        "ideas": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {
                "type": "object",
                "required": ["title", "angle", "score", "why"],
                "properties": {
                    "title": {"type": "string"},
                    "angle": {"type": "string"},
                    "score": {"type": "number", "minimum": 0, "maximum": 10},
                    "why": {"type": "string"},
                },
            },
        },
        "best": {"type": "integer", "minimum": 0, "maximum": 2},
    },
}

SCRIPT = {
    "type": "object",
    "required": ["hooks", "best_hook", "script", "target_s", "sections"],
    "properties": {
        "hooks": {"type": "array", "minItems": 5, "maxItems": 5, "items": {"type": "string"}},
        "best_hook": {"type": "integer", "minimum": 0, "maximum": 4},
        "script": {"type": "string", "minLength": 20},
        "target_s": {"type": "number", "minimum": 5},
        "sections": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["start_s", "end_s", "title", "text"],
                "properties": {
                    "start_s": {"type": "number"},
                    "end_s": {"type": "number"},
                    "title": {"type": "string"},
                    "text": {"type": "string"},
                },
            },
        },
    },
}

SCENE = {
    "type": "object",
    "required": ["n", "duration_s", "visual_prompt", "voiceover", "on_screen_text"],
    "properties": {
        "n": {"type": "integer", "minimum": 1},
        "duration_s": {"type": "number", "minimum": 1, "maximum": 60},
        "visual_prompt": {"type": "string", "minLength": 5},
        "voiceover": {"type": "string"},
        "on_screen_text": {"type": "string"},
        "kind": {"enum": ["veo", "image", "motion"]},
        "motion": {
            "type": "object",
            "required": ["type"],
            "properties": {
                "type": {"enum": ["code", "bullets", "title"]},
                "title": {"type": "string"},
                "subtitle": {"type": "string"},
                "code": {"type": "string"},
                "language": {"type": "string"},
                "filename": {"type": "string"},
                "bullets": {"type": "array", "items": {"type": "string"}},
            },
        },
        "realistic": {"type": "boolean"},
    },
}

STORYBOARD = {
    "type": "object",
    "required": ["scenes"],
    "properties": {"scenes": {"type": "array", "minItems": 1, "items": SCENE}},
}

PACKAGE = {
    "type": "object",
    "required": ["titles", "best_title", "description", "tags", "hashtags", "thumbnail_text"],
    "properties": {
        "titles": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {"type": "string", "maxLength": 100},
        },
        "best_title": {"type": "integer", "minimum": 0, "maximum": 2},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "thumbnail_text": {"type": "string", "maxLength": 40},
        "localizations": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["title", "description"],
                "properties": {
                    "title": {"type": "string", "maxLength": 100},
                    "description": {"type": "string"},
                },
            },
        },
    },
}

POLICY = {
    "type": "object",
    "required": ["pass", "issues"],
    "properties": {"pass": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"}}},
}
