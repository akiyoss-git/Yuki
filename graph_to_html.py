"""Generate HTML visualization of LightRAG knowledge graph."""
import json
from pathlib import Path

try:
    import networkx as nx
except ImportError:
    nx = None

GRAPHML_PATH = Path("memory/Yuki/lightrag/graph_chunk_entity_relation.graphml")
OUTPUT_PATH = Path("lightrag_graph.html")

TYPE_COLORS = {
    "PERSON": "#FF6B6B",
    "CONCEPT": "#4ECDC4",
    "ORGANIZATION": "#45B7D1",
    "LOCATION": "#96CEB4",
    "EVENT": "#FFEAA7",
    "OBJECT": "#DDA0DD",
    "ENTITY": "#98D8C8",
}


def load_graph():
    if nx is not None:
        try:
            G = nx.read_graphml(str(GRAPHML_PATH))
            print(f"Loaded via networkx: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
            return G
        except Exception as e:
            print(f"networkx failed: {e}")
    return None


def parse_graphml_manual():
    import xml.etree.ElementTree as ET
    tree = ET.parse(str(GRAPHML_PATH))
    root = tree.getroot()
    ns = {"g": "http://graphml.graphdrawing.org/xmlns"}

    nodes = {}
    edges = []

    for node in root.findall(".//g:node", ns):
        nid = node.get("id")
        label = nid
        description = ""
        entity_type = "ENTITY"
        for data in node.findall("g:data", ns):
            key = data.get("key")
            text = (data.text or "").strip()
            if text.startswith("{"):
                try:
                    obj = json.loads(text)
                    label = obj.get("entity_name", obj.get("description", nid))
                    description = obj.get("description", "")
                    entity_type = obj.get("entity_type", "ENTITY").upper()
                except Exception:
                    label = text[:120]
            else:
                label = text[:120]
        nodes[nid] = {"label": label, "description": description, "type": entity_type}

    for edge in root.findall(".//g:edge", ns):
        src = edge.get("source")
        tgt = edge.get("target")
        weight = 1.0
        description = ""
        for data in edge.findall("g:data", ns):
            key = data.get("key")
            text = (data.text or "").strip()
            if text.startswith("{"):
                try:
                    obj = json.loads(text)
                    weight = float(obj.get("weight", 1.0))
                    description = obj.get("description", obj.get("keywords", ""))
                except Exception:
                    description = text[:120]
            else:
                description = text[:120]
        edges.append({"source": src, "target": tgt, "weight": weight, "description": description})

    print(f"Loaded manually: {len(nodes)} nodes, {len(edges)} edges")
    return {"nodes": nodes, "edges": edges}


def extract_nodes_edges(G):
    """Convert networkx graph to nodes/edges lists."""
    if "nodes" in G:
        return G["nodes"], G["edges"]

    nodes_list = []
    for nid, ndata in G.nodes(data=True):
        desc = ndata.get("description", "")
        label = str(nid)[:120]
        etype = "ENTITY"
        if desc.startswith("{"):
            try:
                obj = json.loads(desc)
                label = obj.get("entity_name", str(nid)[:120])
                etype = obj.get("entity_type", "ENTITY").upper()
                desc = obj.get("description", "")
            except Exception:
                pass
        nodes_list.append({"id": str(nid), "label": label, "description": desc, "type": etype})

    edges_list = []
    for src, tgt, edata in G.edges(data=True):
        desc = edata.get("description", "")
        weight = edata.get("weight", 1.0)
        if str(desc).startswith("{"):
            try:
                obj = json.loads(desc)
                desc = obj.get("description", obj.get("keywords", ""))
            except Exception:
                pass
        edges_list.append({"source": str(src), "target": str(tgt), "weight": float(weight) if weight else 1.0, "description": str(desc)[:120]})

    return nodes_list, edges_list


def generate_html(nodes_list, edges_list):
    node_count = len(nodes_list)
    edge_count = len(edges_list)

    # Assign colors
    for n in nodes_list:
        n["color"] = TYPE_COLORS.get(n["type"], "#98D8C8")

    nodes_json = json.dumps(nodes_list, ensure_ascii=False)
    edges_json = json.dumps(edges_list, ensure_ascii=False)
    colors_json = json.dumps(TYPE_COLORS)

    html = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Yuki LightRAG — Graph</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { background: #0a0a1a; color: #e0e0e0; font-family: 'Segoe UI', sans-serif; overflow: hidden; }
#graph-container { width: 100vw; height: 100vh; }
canvas { display: block; }

.top-bar {
    position: fixed; top: 0; left: 0; right: 0; z-index: 100;
    background: rgba(10, 10, 30, 0.85); backdrop-filter: blur(10px);
    padding: 10px 20px; display: flex; align-items: center; gap: 15px;
    border-bottom: 1px solid rgba(255,255,255,0.1);
}
.top-bar h1 { font-size: 16px; font-weight: 600; color: #a78bfa; }
.top-bar span { font-size: 12px; color: #888; }
.stats { display: flex; gap: 20px; margin-left: auto; }
.stat { text-align: center; }
.stat-value { font-size: 18px; font-weight: bold; color: #7dd3fc; }
.stat-label { font-size: 10px; color: #888; text-transform: uppercase; }
.search-box {
    background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.15);
    border-radius: 8px; padding: 6px 12px; color: #e0e0e0; font-size: 13px;
    outline: none; width: 200px;
}
.search-box::placeholder { color: #666; }
.search-box:focus { border-color: #a78bfa; }

.tooltip {
    position: fixed; z-index: 200; background: rgba(15, 15, 35, 0.95);
    backdrop-filter: blur(10px); border: 1px solid rgba(167, 139, 250, 0.3);
    border-radius: 12px; padding: 14px 18px; max-width: 350px;
    pointer-events: none; opacity: 0; transition: opacity 0.2s;
    box-shadow: 0 8px 30px rgba(0,0,0,0.5);
}
.tooltip.visible { opacity: 1; }
.tooltip-title { font-size: 14px; font-weight: 600; color: #a78bfa; margin-bottom: 6px; }
.tooltip-type { font-size: 11px; padding: 2px 8px; border-radius: 4px; display: inline-block; margin-bottom: 8px; }
.tooltip-desc { font-size: 12px; color: #bbb; line-height: 1.5; }

.legend {
    position: fixed; bottom: 20px; left: 20px; z-index: 100;
    background: rgba(10, 10, 30, 0.85); backdrop-filter: blur(10px);
    border: 1px solid rgba(255,255,255,0.1); border-radius: 12px;
    padding: 14px 18px;
}
.legend h3 { font-size: 12px; color: #888; text-transform: uppercase; margin-bottom: 8px; }
.legend-item { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; font-size: 12px; }
.legend-dot { width: 10px; height: 10px; border-radius: 50%; }

.controls {
    position: fixed; bottom: 20px; right: 20px; z-index: 100;
    display: flex; flex-direction: column; gap: 8px;
}
.ctrl-btn {
    background: rgba(10, 10, 30, 0.85); backdrop-filter: blur(10px);
    border: 1px solid rgba(255,255,255,0.15); border-radius: 8px;
    color: #e0e0e0; padding: 8px 12px; font-size: 16px; cursor: pointer;
    width: 40px; height: 40px; display: flex; align-items: center; justify-content: center;
}
.ctrl-btn:hover { border-color: #a78bfa; }

.sidebar {
    position: fixed; top: 50px; right: -350px; width: 340px; bottom: 0; z-index: 150;
    background: rgba(10, 10, 30, 0.95); backdrop-filter: blur(10px);
    border-left: 1px solid rgba(255,255,255,0.1); padding: 16px;
    transition: right 0.3s ease; overflow-y: auto;
}
.sidebar.open { right: 0; }
.sidebar h2 { font-size: 14px; color: #a78bfa; margin-bottom: 12px; }
.entity-item {
    padding: 8px 10px; border-radius: 6px; margin-bottom: 4px;
    cursor: pointer; font-size: 12px; transition: background 0.15s;
}
.entity-item:hover { background: rgba(167, 139, 250, 0.15); }
.entity-item .name { font-weight: 600; }
.entity-item .type { font-size: 10px; color: #888; }
</style>
</head>
<body>

<div class="top-bar">
    <h1>&#129504; Yuki LightRAG</h1>
    <span>Граф знаний</span>
    <div class="stats">
        <div class="stat"><div class="stat-value" id="node-count">""" + str(node_count) + """</div><div class="stat-label">Сущности</div></div>
        <div class="stat"><div class="stat-value" id="edge-count">""" + str(edge_count) + """</div><div class="stat-label">Связи</div></div>
    </div>
    <input class="search-box" id="search" type="text" placeholder="&#128269; Поиск...">
</div>

<canvas id="graph-container"></canvas>

<div class="tooltip" id="tooltip">
    <div class="tooltip-title" id="tt-title"></div>
    <div class="tooltip-type" id="tt-type"></div>
    <div class="tooltip-desc" id="tt-desc"></div>
</div>

<div class="legend" id="legend"></div>

<div class="controls">
    <button class="ctrl-btn" id="zoom-in" title="Приблизить">+</button>
    <button class="ctrl-btn" id="zoom-out" title="Отдалить">&minus;</button>
    <button class="ctrl-btn" id="reset-view" title="Сброс">&#8962;</button>
    <button class="ctrl-btn" id="toggle-list" title="Список">&#9776;</button>
</div>

<div class="sidebar" id="sidebar">
    <h2>&#128203; Все сущности</h2>
    <div id="entity-list"></div>
</div>

<script>
const nodes = """ + nodes_json + """;
const edges = """ + edges_json + """;
const typeColors = """ + colors_json + """;

function getColor(type) {
    return typeColors[type] || typeColors["ENTITY"] || "#98D8C8";
}

nodes.forEach(function(n) {
    n.color = getColor(n.type);
    n.x = Math.random() * 800 - 400;
    n.y = Math.random() * 600 - 300;
    n.vx = 0;
    n.vy = 0;
    n.radius = 4 + Math.random() * 4;
});

var canvas = document.getElementById("graph-container");
var ctx = canvas.getContext("2d");
var width, height;

function resize() {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
}
resize();
window.addEventListener("resize", resize);

var cam = { x: 0, y: 0, zoom: 1 };

function toScreen(x, y) {
    return {
        x: (x - cam.x) * cam.zoom + width / 2,
        y: (y - cam.y) * cam.zoom + height / 2
    };
}

function toWorld(sx, sy) {
    return {
        x: (sx - width / 2) / cam.zoom + cam.x,
        y: (sy - height / 2) / cam.zoom + cam.y
    };
}

function simulate() {
    var alpha = 0.3;
    var repulsion = 8000;
    var attraction = 0.005;
    var centerGravity = 0.01;

    for (var i = 0; i < nodes.length; i++) {
        for (var j = i + 1; j < nodes.length; j++) {
            var dx = nodes[j].x - nodes[i].x;
            var dy = nodes[j].y - nodes[i].y;
            var dist = Math.sqrt(dx * dx + dy * dy) || 1;
            var force = repulsion / (dist * dist);
            nodes[i].vx -= (dx / dist) * force * alpha;
            nodes[i].vy -= (dy / dist) * force * alpha;
            nodes[j].vx += (dx / dist) * force * alpha;
            nodes[j].vy += (dy / dist) * force * alpha;
        }
    }

    edges.forEach(function(e) {
        var src = nodes.find(function(n) { return n.id === e.source; });
        var tgt = nodes.find(function(n) { return n.id === e.target; });
        if (!src || !tgt) return;
        var dx = tgt.x - src.x;
        var dy = tgt.y - src.y;
        var dist = Math.sqrt(dx * dx + dy * dy) || 1;
        var force = (dist - 100) * attraction;
        src.vx += (dx / dist) * force * alpha;
        src.vy += (dy / dist) * force * alpha;
        tgt.vx -= (dx / dist) * force * alpha;
        tgt.vy -= (dy / dist) * force * alpha;
    });

    nodes.forEach(function(n) {
        n.vx -= n.x * centerGravity * alpha;
        n.vy -= n.y * centerGravity * alpha;
    });

    nodes.forEach(function(n) {
        if (n === dragNode) return;
        n.vx *= 0.85;
        n.vy *= 0.85;
        n.x += n.vx;
        n.y += n.vy;
    });
}

var dragNode = null;
var isDragging = false;

canvas.addEventListener("mousedown", function(e) {
    var world = toWorld(e.clientX, e.clientY);
    for (var i = 0; i < nodes.length; i++) {
        var n = nodes[i];
        var dx = world.x - n.x;
        var dy = world.y - n.y;
        if (Math.sqrt(dx * dx + dy * dy) < n.radius + 5) {
            dragNode = n;
            isDragging = true;
            return;
        }
    }
});

canvas.addEventListener("mousemove", function(e) {
    if (isDragging && dragNode) {
        var world = toWorld(e.clientX, e.clientY);
        dragNode.x = world.x;
        dragNode.y = world.y;
        dragNode.vx = 0;
        dragNode.vy = 0;
    }
    handleHover(e);
});

canvas.addEventListener("mouseup", function() { dragNode = null; isDragging = false; });

var isPanning = false;
var panStart = null;

canvas.addEventListener("mousedown", function(e) {
    if (!isDragging) { isPanning = true; panStart = { x: e.clientX, y: e.clientY }; }
});
canvas.addEventListener("mousemove", function(e) {
    if (isPanning && panStart) {
        cam.x -= (e.clientX - panStart.x) / cam.zoom;
        cam.y -= (e.clientY - panStart.y) / cam.zoom;
        panStart = { x: e.clientX, y: e.clientY };
    }
});
canvas.addEventListener("mouseup", function() { isPanning = false; panStart = null; });

canvas.addEventListener("wheel", function(e) {
    e.preventDefault();
    var zoomFactor = e.deltaY > 0 ? 0.9 : 1.1;
    cam.zoom *= zoomFactor;
    cam.zoom = Math.max(0.1, Math.min(5, cam.zoom));
}, { passive: false });

var tooltip = document.getElementById("tooltip");
var ttTitle = document.getElementById("tt-title");
var ttType = document.getElementById("tt-type");
var ttDesc = document.getElementById("tt-desc");

function handleHover(e) {
    if (isDragging) return;
    var world = toWorld(e.clientX, e.clientY);
    var found = null;
    for (var i = 0; i < nodes.length; i++) {
        var n = nodes[i];
        var dx = world.x - n.x;
        var dy = world.y - n.y;
        if (Math.sqrt(dx * dx + dy * dy) < n.radius + 5) {
            found = n;
            break;
        }
    }
    if (found) {
        ttTitle.textContent = found.label;
        ttType.textContent = found.type || "entity";
        ttType.style.background = found.color + "33";
        ttType.style.color = found.color;
        ttDesc.textContent = found.description || "Нет описания";
        tooltip.style.left = (e.clientX + 15) + "px";
        tooltip.style.top = (e.clientY - 10) + "px";
        tooltip.classList.add("visible");
    } else {
        tooltip.classList.remove("visible");
    }
}

var highlightNodes = new Set();
var highlightEdges = new Set();

function render() {
    ctx.clearRect(0, 0, width, height);

    ctx.strokeStyle = "rgba(255,255,255,0.03)";
    ctx.lineWidth = 1;
    var gridSize = 50 * cam.zoom;
    var offsetX = (-cam.x * cam.zoom + width / 2) % gridSize;
    var offsetY = (-cam.y * cam.zoom + height / 2) % gridSize;
    for (var x = offsetX; x < width; x += gridSize) {
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
    }
    for (var y = offsetY; y < height; y += gridSize) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
    }

    var hasHighlight = highlightNodes.size > 0;

    edges.forEach(function(e, i) {
        var src = nodes.find(function(n) { return n.id === e.source; });
        var tgt = nodes.find(function(n) { return n.id === e.target; });
        if (!src || !tgt) return;
        var s = toScreen(src.x, src.y);
        var t = toScreen(tgt.x, tgt.y);
        ctx.beginPath();
        ctx.moveTo(s.x, s.y);
        ctx.lineTo(t.x, t.y);
        if (hasHighlight && !highlightEdges.has(i)) {
            ctx.strokeStyle = "rgba(255,255,255,0.03)";
        } else {
            ctx.strokeStyle = "rgba(167, 139, 250, 0.15)";
        }
        ctx.lineWidth = Math.max(0.5, (e.weight || 1) * cam.zoom);
        ctx.stroke();
    });

    nodes.forEach(function(n) {
        var s = toScreen(n.x, n.y);
        var r = n.radius * cam.zoom;

        if (hasHighlight && !highlightNodes.has(n.id)) {
            ctx.beginPath();
            ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
            ctx.fillStyle = "rgba(255,255,255,0.05)";
            ctx.fill();
            return;
        }

        var grad = ctx.createRadialGradient(s.x, s.y, 0, s.x, s.y, r * 3);
        grad.addColorStop(0, n.color + "40");
        grad.addColorStop(1, n.color + "00");
        ctx.beginPath();
        ctx.arc(s.x, s.y, r * 3, 0, Math.PI * 2);
        ctx.fillStyle = grad;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
        ctx.fillStyle = n.color;
        ctx.fill();

        if (cam.zoom > 0.5) {
            ctx.font = Math.max(9, 11 * cam.zoom) + "px 'Segoe UI'";
            ctx.fillStyle = "#e0e0e0";
            ctx.textAlign = "left";
            ctx.fillText(n.label, s.x + r + 4, s.y + 4);
        }
    });
}

var ticks = 0;
function loop() {
    if (ticks < 500) {
        simulate();
        ticks++;
    }
    render();
    requestAnimationFrame(loop);
}

var searchInput = document.getElementById("search");
searchInput.addEventListener("input", function(e) {
    var q = e.target.value.toLowerCase().trim();
    highlightNodes.clear();
    highlightEdges.clear();
    if (!q) { render(); return; }
    nodes.forEach(function(n) {
        if (n.label.toLowerCase().indexOf(q) >= 0 || (n.description || "").toLowerCase().indexOf(q) >= 0) {
            highlightNodes.add(n.id);
            edges.forEach(function(edge, ei) {
                if (edge.source === n.id || edge.target === n.id) highlightEdges.add(ei);
            });
        }
    });
});

document.getElementById("zoom-in").addEventListener("click", function() { cam.zoom = Math.min(5, cam.zoom * 1.3); });
document.getElementById("zoom-out").addEventListener("click", function() { cam.zoom = Math.max(0.1, cam.zoom / 1.3); });
document.getElementById("reset-view").addEventListener("click", function() { cam = { x: 0, y: 0, zoom: 1 }; });

var sidebar = document.getElementById("sidebar");
document.getElementById("toggle-list").addEventListener("click", function() {
    sidebar.classList.toggle("open");
});

var entityList = document.getElementById("entity-list");
nodes.sort(function(a, b) { return a.label.localeCompare(b.label, "ru"); }).forEach(function(n) {
    var div = document.createElement("div");
    div.className = "entity-item";
    div.innerHTML = '<div class="name" style="color:' + n.color + '">' + n.label + '</div><div class="type">' + (n.type || "entity") + '</div>';
    div.addEventListener("click", function() {
        cam.x = n.x;
        cam.y = n.y;
        cam.zoom = 2;
        sidebar.classList.remove("open");
    });
    entityList.appendChild(div);
});

var legend = document.getElementById("legend");
var typesSet = {};
nodes.forEach(function(n) { typesSet[n.type || "ENTITY"] = true; });
var types = Object.keys(typesSet).sort();
var legendHTML = "<h3>Типы</h3>";
types.forEach(function(t) {
    var color = getColor(t);
    var count = 0;
    nodes.forEach(function(n) { if ((n.type || "ENTITY") === t) count++; });
    legendHTML += '<div class="legend-item"><div class="legend-dot" style="background:' + color + '"></div>' + t + ' (' + count + ')</div>';
});
legend.innerHTML = legendHTML;

loop();
</script>
</body>
</html>"""
    return html


def main():
    print("Loading graph...")
    G = load_graph()
    if G is None:
        G = parse_graphml_manual()

    nodes_list, edges_list = extract_nodes_edges(G)
    print(f"Nodes: {len(nodes_list)}, Edges: {len(edges_list)}")

    print("Generating HTML...")
    html = generate_html(nodes_list, edges_list)
    OUTPUT_PATH.write_text(html, encoding="utf-8")
    print(f"Done! Open: {OUTPUT_PATH.absolute()}")


if __name__ == "__main__":
    main()
