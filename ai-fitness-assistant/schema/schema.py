
schema = {
    "class": "Exercise",
    "description": "A catalog of fitness exercises with muscles, equipment, and metadata.",
    "vectorizer": "text2vec-huggingface", 
    "moduleConfig": {
        "text2vec-huggingface": {
            "modelName": "sentence-transformers/all-MiniLM-L6-v2",
            "modelVersion": "1.0.0",
            "vectorizeClassName": True
        }
    },
    "properties": [
        {
            "name": "exercise_id",
            "dataType": ["string"],
            "description": "Unique ID for the exercise",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "name",
            "dataType": ["text"],
            "description": "Name of the exercise",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "primary_muscles",
            "dataType": ["text[]"],
            "description": "Primary muscles targeted by the exercise",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "secondary_muscles",
            "dataType": ["text[]"],
            "description": "Secondary muscles targeted by the exercise",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "equipment",
            "dataType": ["text[]"],
            "description": "Equipment required (e.g., dumbbell, barbell, bodyweight)",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "category",
            "dataType": ["text"],
            "description": "Category such as strength, cardio, mobility",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "exercise_type",
            "dataType": ["text"],
            "description": "Type such as compound, isolation, isometric",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "is_bodyweight",
            "dataType": ["boolean"],
                "description": "Whether it is a bodyweight exercise",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "is_weighted",
            "dataType": ["boolean"],
            "description": "Whether it requires external weight",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "is_isometric",
            "dataType": ["boolean"],
            "description": "Whether it is an isometric hold",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        },
        {
            "name": "notes",
            "dataType": ["text"],
            "description": "Additional notes or comments",
            "moduleConfig": {
                "text2vec-huggingface": {
                    "vectorizeClassName": False,
                    "skip": False
                }
            }
        }
    ]
}
