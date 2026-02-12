"""
SOS Emergency App - FastAPI Backend with OSMnx Map Data
Provides map data with safety scores for Patia, Bhubaneswar
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import osmnx as ox
import networkx as nx
import random
import json
from typing import Dict, List, Any
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="SOS Emergency Map API",
    description="Map data service with safety scores for emergency routing",
    version="1.0.0"
)

# Enable CORS for frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify your frontend domain
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache for map data
cached_map_data = None


def assign_safety_scores(G):
    """
    Assign random safety scores (1-5) to all edges in the graph
    5 = Very Safe (well-lit, busy areas)
    4 = Safe (residential areas)
    3 = Moderate (mixed areas)
    2 = Less Safe (isolated areas)
    1 = Unsafe (poorly lit, isolated)
    """
    for u, v, key, data in G.edges(keys=True, data=True):
        # Assign random safety score
        safety_score = random.randint(1, 5)
        
        # Add safety attributes
        G[u][v][key]['safety_score'] = safety_score
        G[u][v][key]['safety_level'] = get_safety_level(safety_score)
        G[u][v][key]['is_emergency_route'] = safety_score >= 4
        
        # Optional: Assign safety factors based on road type
        highway_type = data.get('highway', 'unknown')
        if isinstance(highway_type, list):
            highway_type = highway_type[0]
        
        # Adjust score based on road type (more realistic)
        if highway_type in ['primary', 'secondary', 'trunk']:
            G[u][v][key]['safety_score'] = max(safety_score, 4)  # Major roads tend to be safer
        elif highway_type in ['residential', 'living_street']:
            G[u][v][key]['safety_score'] = random.randint(3, 5)
        elif highway_type in ['footway', 'path', 'track']:
            G[u][v][key]['safety_score'] = random.randint(1, 3)
    
    return G


def get_safety_level(score: int) -> str:
    """Convert numeric safety score to text level"""
    levels = {
        5: "Very Safe",
        4: "Safe",
        3: "Moderate",
        2: "Less Safe",
        1: "Unsafe"
    }
    return levels.get(score, "Unknown")


def get_safety_color(score: int) -> str:
    """Get color code for safety visualization"""
    colors = {
        5: "#00E676",  # Green - Very Safe
        4: "#76FF03",  # Light Green - Safe
        3: "#FFD600",  # Yellow - Moderate
        2: "#FF6D00",  # Orange - Less Safe
        1: "#FF1744"   # Red - Unsafe
    }
    return colors.get(score, "#9E9E9E")


def convert_graph_to_geojson(G) -> Dict[str, Any]:
    """
    Convert NetworkX graph to GeoJSON format with safety scores
    """
    # Get nodes and edges as GeoDataFrames
    nodes, edges = ox.graph_to_gdfs(G, nodes=True, edges=True)
    
    # Convert edges to GeoJSON
    features = []
    
    for idx, row in edges.iterrows():
        # Extract edge data
        u, v, key = idx
        
        feature = {
            "type": "Feature",
            "geometry": json.loads(row['geometry'].to_json()),
            "properties": {
                "osmid": str(row.get('osmid', '')),
                "name": row.get('name', 'Unnamed Road'),
                "highway": row.get('highway', 'unknown'),
                "length": round(row.get('length', 0), 2),
                "safety_score": row.get('safety_score', 3),
                "safety_level": row.get('safety_level', 'Moderate'),
                "safety_color": get_safety_color(row.get('safety_score', 3)),
                "is_emergency_route": row.get('is_emergency_route', False),
                "oneway": row.get('oneway', False),
                "maxspeed": row.get('maxspeed', 'unknown'),
                "u": u,
                "v": v,
                "key": key
            }
        }
        features.append(feature)
    
    # Create GeoJSON FeatureCollection
    geojson = {
        "type": "FeatureCollection",
        "features": features,
        "metadata": {
            "total_roads": len(features),
            "area": "Patia, Bhubaneswar",
            "network_type": "walk",
            "safety_scores": {
                "very_safe": sum(1 for f in features if f['properties']['safety_score'] == 5),
                "safe": sum(1 for f in features if f['properties']['safety_score'] == 4),
                "moderate": sum(1 for f in features if f['properties']['safety_score'] == 3),
                "less_safe": sum(1 for f in features if f['properties']['safety_score'] == 2),
                "unsafe": sum(1 for f in features if f['properties']['safety_score'] == 1),
            }
        }
    }
    
    return geojson


def load_map_data():
    """Load and process map data for Patia, Bhubaneswar"""
    global cached_map_data
    
    if cached_map_data is not None:
        logger.info("Returning cached map data")
        return cached_map_data
    
    try:
        logger.info("Downloading map data for Patia, Bhubaneswar...")
        
        # Download street network from OpenStreetMap
        # Using 'walk' network type to include pedestrian paths
        G = ox.graph_from_place(
            'Patia, Bhubaneswar, Odisha, India',
            network_type='walk',
            simplify=True
        )
        
        logger.info(f"Downloaded graph with {len(G.nodes)} nodes and {len(G.edges)} edges")
        
        # Assign safety scores to all edges
        logger.info("Assigning safety scores to roads...")
        G = assign_safety_scores(G)
        
        # Convert to GeoJSON
        logger.info("Converting to GeoJSON...")
        geojson = convert_graph_to_geojson(G)
        
        # Cache the result
        cached_map_data = geojson
        
        logger.info(f"Map data ready: {geojson['metadata']['total_roads']} roads processed")
        
        return geojson
        
    except Exception as e:
        logger.error(f"Error loading map data: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to load map data: {str(e)}")


@app.get("/")
async def root():
    """API root endpoint"""
    return {
        "message": "SOS Emergency Map API",
        "version": "1.0.0",
        "endpoints": {
            "map_data": "/map-data",
            "safety_stats": "/safety-stats",
            "safe_routes": "/safe-routes",
            "health": "/health"
        }
    }


@app.get("/map-data")
async def get_map_data():
    """
    Get map data with safety scores for Patia, Bhubaneswar
    
    Returns GeoJSON with road network and safety scores (1-5)
    """
    try:
        geojson = load_map_data()
        return JSONResponse(content=geojson)
    except Exception as e:
        logger.error(f"Error in /map-data endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/safety-stats")
async def get_safety_stats():
    """
    Get statistics about road safety scores
    """
    try:
        geojson = load_map_data()
        metadata = geojson.get('metadata', {})
        
        total = metadata.get('total_roads', 0)
        scores = metadata.get('safety_scores', {})
        
        return {
            "total_roads": total,
            "safety_distribution": scores,
            "safety_percentages": {
                "very_safe": round((scores.get('very_safe', 0) / total * 100), 2) if total > 0 else 0,
                "safe": round((scores.get('safe', 0) / total * 100), 2) if total > 0 else 0,
                "moderate": round((scores.get('moderate', 0) / total * 100), 2) if total > 0 else 0,
                "less_safe": round((scores.get('less_safe', 0) / total * 100), 2) if total > 0 else 0,
                "unsafe": round((scores.get('unsafe', 0) / total * 100), 2) if total > 0 else 0,
            },
            "emergency_routes": sum(1 for f in geojson['features'] if f['properties']['is_emergency_route'])
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/safe-routes")
async def get_safe_routes(min_safety_score: int = 4):
    """
    Get only roads with high safety scores (emergency routes)
    
    Query params:
    - min_safety_score: Minimum safety score (1-5), default is 4
    """
    try:
        if min_safety_score < 1 or min_safety_score > 5:
            raise HTTPException(status_code=400, detail="min_safety_score must be between 1 and 5")
        
        geojson = load_map_data()
        
        # Filter for safe routes
        safe_features = [
            f for f in geojson['features'] 
            if f['properties']['safety_score'] >= min_safety_score
        ]
        
        safe_geojson = {
            "type": "FeatureCollection",
            "features": safe_features,
            "metadata": {
                "total_safe_roads": len(safe_features),
                "min_safety_score": min_safety_score,
                "area": "Patia, Bhubaneswar"
            }
        }
        
        return JSONResponse(content=safe_geojson)
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



@app.post("/reload-map")
async def reload_map():
    """Force reload map data (clears cache)"""
    global cached_map_data
    cached_map_data = None
    
    try:
        geojson = load_map_data()
        return {
            "status": "success",
            "message": "Map data reloaded",
            "total_roads": geojson['metadata']['total_roads']
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    
    # Pre-load map data on startup
    logger.info("Pre-loading map data...")
    try:
        load_map_data()
        logger.info("Map data pre-loaded successfully")
    except Exception as e:
        logger.error(f"Failed to pre-load map data: {str(e)}")
    
    # Run the server
    uvicorn.run(
        app, 
        host="0.0.0.0", 
        port=8000,
        log_level="info"
    )
