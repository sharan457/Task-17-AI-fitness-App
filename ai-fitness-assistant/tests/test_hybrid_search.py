#!/usr/bin/env python3
"""
Test script for hybrid_search() function
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent.parent))

# Load environment variables
load_dotenv(Path(__file__).parent.parent / ".env")

import weaviate
from services.rag import hybrid_search, build_document_text
from weaviate.exceptions import WeaviateQueryError

def bm25_search(client: weaviate.WeaviateClient, query: str, k: int = 8, trainer: str | None = None):
    """Test BM25 search function."""
    if not client.collections.exists("Exercise"):
        raise RuntimeError("Exercise collection does not exist; create/ingest before querying.")
    coll = client.collections.get("Exercise")
    try:
        where_filter = None
        if trainer:
            where_filter = weaviate.classes.query.Filter.by_property("trainer").equal(trainer)
        result = coll.query.bm25(
            query=query,
            limit=k,
            return_properties=["legacy_id", "legacy_name", "base_exercise_refined", "base_exercise", "primary_muscle_group", "secondary_muscle_group", "equipment_name", "category", "weighted", "isometric", "trainer", "video", "is_video"],
            filters=where_filter,
        )
        hits = []
        for o in result.objects or []:
            hits.append(dict(o.properties or {}))
        return hits
    except WeaviateQueryError:
        return []

def test_hybrid_search():
    """Test the hybrid_search function with various queries."""
    
    # Connect to Weaviate
    try:
        client = weaviate.connect_to_weaviate_cloud(
            cluster_url=os.getenv("WEAVIATE_CLUSTER_URL"),
            auth_credentials=weaviate.auth.AuthApiKey(os.getenv("WEAVIATE_API_KEY"))
        )
        print("✅ Connected to Weaviate cluster")
    except Exception as e:
        print(f"❌ Failed to connect to Weaviate: {e}")
        return
    
    # Test queries
    test_queries = [
        "best chest workouts"
    ]
    
    print("\n" + "="*80)
    print("TESTING HYBRID vs BM25 SEARCH COMPARISON")
    print("="*80)
    
    for i, query in enumerate(test_queries, 1):
        print(f"\n{i}. Testing query: '{query}'")
        print("=" * 60)
        
        try:
            # Test BM25 search
            print("\n🔍 BM25 SEARCH (Keyword-only):")
            print("-" * 40)
            bm25_results = bm25_search(client, query, k=3)
            
            if not bm25_results:
                print("   ❌ No BM25 results found")
            else:
                for j, exercise in enumerate(bm25_results[:3], 1):
                    name = exercise.get('legacy_name', '') or exercise.get('base_exercise_refined', '') or exercise.get('base_exercise', '')
                    primary = ', '.join(exercise.get('primary_muscle_group', []) or [])
                    equipment = exercise.get('equipment_name', 'N/A')
                    
                    print(f"   {j}. {name}")
                    print(f"      Muscles: {primary}")
                    print(f"      Equipment: {equipment}")
            
            # Test Hybrid search with different alpha values
            print(f"\n🤖 HYBRID SEARCH:")
            print("-" * 40)
            
            for alpha in [0.3, 0.5, 0.7]:
                print(f"\n   Alpha {alpha} (Vector: {int(alpha*100)}%, Keyword: {int((1-alpha)*100)}%):")
                hybrid_results = hybrid_search(client, query, k=3, alpha=alpha)
                
                if not hybrid_results:
                    print("   ❌ No hybrid results found")
                    continue
                
                for j, exercise in enumerate(hybrid_results[:3], 1):
                    name = exercise.get('legacy_name', '') or exercise.get('base_exercise_refined', '') or exercise.get('base_exercise', '')
                    primary = ', '.join(exercise.get('primary_muscle_group', []) or [])
                    equipment = exercise.get('equipment_name', 'N/A')
                    
                    print(f"   {j}. {name}")
                    print(f"      Muscles: {primary}")
                    print(f"      Equipment: {equipment}")
                
        except Exception as e:
            print(f"   ❌ Error: {e}")
    
    # Test with specific trainer filter
    print(f"\n\n{'='*80}")
    print("TESTING WITH TRAINER FILTER (BM25 vs HYBRID)")
    print("="*80)
    
    trainer_queries = [
        ("best chest workouts", "sharan")
    ]
    
    for query, trainer in trainer_queries:
        print(f"\nQuery: '{query}' (Trainer: {trainer})")
        print("=" * 60)
        
        try:
            # BM25 with trainer filter
            print(f"\n🔍 BM25 SEARCH (Trainer: {trainer}):")
            print("-" * 40)
            bm25_results = bm25_search(client, query, k=3, trainer=trainer)
            
            if not bm25_results:
                print("❌ No BM25 results found")
            else:
                for j, exercise in enumerate(bm25_results[:3], 1):
                    name = exercise.get('legacy_name', '') or exercise.get('base_exercise_refined', '') or exercise.get('base_exercise', '')
                    assigned_trainer = exercise.get('trainer', 'Unknown')
                    primary = ', '.join(exercise.get('primary_muscle_group', []) or [])
                    
                    print(f"{j}. {name} (Trainer: {assigned_trainer})")
                    print(f"   Muscles: {primary}")
            
            # Hybrid with trainer filter
            print(f"\n🤖 HYBRID SEARCH (Trainer: {trainer}):")
            print("-" * 40)
            hybrid_results = hybrid_search(client, query, k=3, alpha=0.5, trainer=trainer)
            
            if not hybrid_results:
                print("❌ No hybrid results found")
            else:
                for j, exercise in enumerate(hybrid_results[:3], 1):
                    name = exercise.get('legacy_name', '') or exercise.get('base_exercise_refined', '') or exercise.get('base_exercise', '')
                    assigned_trainer = exercise.get('trainer', 'Unknown')
                    primary = ', '.join(exercise.get('primary_muscle_group', []) or [])
                    
                    print(f"{j}. {name} (Trainer: {assigned_trainer})")
                    print(f"   Muscles: {primary}")
                
        except Exception as e:
            print(f"❌ Error: {e}")
    
    # Test document text building
    print(f"\n\n{'='*80}")
    print("TESTING DOCUMENT TEXT BUILDING")
    print("="*80)
    
    try:
        results = hybrid_search(client, "bench press", k=2, alpha=0.5)
        if results:
            print("Sample document text for first result:")
            print("-" * 50)
            doc_text = build_document_text(results[0])
            print(doc_text)
    except Exception as e:
        print(f"❌ Error: {e}")
    
    # Close connection
    try:
        client.close()
        print(f"\n✅ Connection closed")
    except:
        pass

if __name__ == "__main__":
    test_hybrid_search()
