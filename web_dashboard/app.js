// NDIS Web Dashboard - Simulation & Visualization Controller

// 1. Simulation Engine State
let simInterval = null;
let isRunning = false;
let clock = 0.0;
let nextTaskId = 0;
let lambdaRate = 0.90;      // tasks/ms
let telemetryLag = 50.0;    // ms (tau)
let clockSpeed = 1.0;       // simulation multiplier
let activePolicy = "JSQ";

// Network Nodes
class JSNode {
    constructor(id, type, baseService, capacity) {
        this.id = id;
        this.type = type;
        this.baseService = baseService;
        this.capacity = capacity;
        this.queue = [];
        this.activeTask = null;
        this.telemetryQueueLength = 0;
        this.lastTelemetryUpdateTime = 0.0;
    }
    
    getQueueLength() {
        return this.queue.length + (this.activeTask ? 1 : 0);
    }
    
    isFull() {
        return this.queue.length >= this.capacity;
    }
}

let edgeNodes = [];
let cloudNode = null;

// Metrics tracking
let completedTasks = [];
let runningCompletedCount = 0;
let runningDroppedCount = 0;
let runningCloudCount = 0;
let latenciesArray = [];
let driftSum = 0.0;

// Analytical Charts
let liveChart = null;

// Canvas & Particle Animation
let canvas = null;
let ctx = null;
let particles = [];
const NODE_COORDINATES = {
    cal: { x: 80, y: 240 },
    router: { x: 220, y: 240 },
    edge: [
        { x: 500, y: 70 },
        { x: 500, y: 170 },
        { x: 500, y: 270 },
        { x: 500, y: 370 }
    ],
    cloud: { x: 500, y: 460 }
};

// --------------------------------------------------------------------------
// MATHEMATICAL EXPLANATORY DICTIONARY
// --------------------------------------------------------------------------
const THEORY_DATABASE = {
    JSQ: {
        formula: "Decision:\\;\\arg\\min_{i \\in [1,4]} \\{ Q_{telemetry, i}(t - \\tau) \\}",
        desc: "La política Join-Shortest-Queue enruta cada vector cognitivo hacia el nodo del Edge que presenta la cola más corta en base a la última información disponible. Sin embargo, bajo un retraso de telemetría &tau;, la información sobre las colas se vuelve obsoleta, induciendo sincronización dañina ('efecto manada') donde todos los enrutadores envían sus ráfagas simultáneamente al mismo nodo supuestamente libre, saturándolo instantáneamente."
    },
    RPR: {
        formula: "P(Cloud) = 0.50 \\;\\text{if}\\; a_4 < 0.35; \\;\\text{else}\\; P(Edge_i) = 0.25",
        desc: "Random Priority Routing introduce aleatoriedad para romper la sincronización destructiva del efecto manada. Si la urgencia de la tarea es baja (a_4 < 0.35), la deriva a la Nube con 50% de probabilidad para conservar espacio de Edge. En caso contrario, escoge un Edge aleatoriamente. Aunque reduce los picos de colapso por telemetría obsoleta, desperdicia capacidad óptima del Edge al no tener conciencia real de colas."
    },
    UAER: {
        formula: "Q_{pred} = Q_{telemetry} + \\lambda_{est} \\cdot dt - \\mu_{est} \\cdot dt",
        desc: "Urgency-Aware Edge Routing es nuestra propuesta de enrutamiento predictivo. Divide estructuralmente los vectores cognitivos: alta urgencia (a_4 &ge; 0.70) va estrictamente a Edge; baja urgencia (a_4 < 0.30) o carga de trabajo masiva (a_5 &ge; 0.80) se derivan a la Nube. Para compensar la obsolescencia de telemetría, estima matemáticamente el estado actual de las colas sumando arribos proyectados y restando egresos desde la última actualización, mitigando el 100% del efecto manada."
    }
};

// --------------------------------------------------------------------------
// SIMULATOR INITIALIZATION
// --------------------------------------------------------------------------
function initSimulator() {
    clock = 0.0;
    nextTaskId = 0;
    completedTasks = [];
    runningCompletedCount = 0;
    runningDroppedCount = 0;
    runningCloudCount = 0;
    latenciesArray = [];
    driftSum = 0.0;
    particles = [];
    
    // Create Nodes
    edgeNodes = [
        new JSNode("Edge_0", "Edge", 10.0, 30),
        new JSNode("Edge_1", "Edge", 10.0, 30),
        new JSNode("Edge_2", "Edge", 10.0, 30),
        new JSNode("Edge_3", "Edge", 10.0, 30)
    ];
    cloudNode = new JSNode("Cloud", "Cloud", 30.0, 10000);
}

// --------------------------------------------------------------------------
// DISCRETE EVENT GENERATION & LOOP
// --------------------------------------------------------------------------
let nextArrivalClock = 0.0;
let nextTelemetryClock = 0.0;

function startSimulationLoop() {
    if (isRunning) return;
    isRunning = true;
    
    // Update indicator
    const statusText = document.getElementById("simulator-status-text");
    const indicator = document.querySelector(".pulse-indicator");
    statusText.innerText = "MOTOR EN EJECUCIÓN";
    indicator.classList.add("active");
    
    nextArrivalClock = clock + getRandomInterarrivalTime(lambdaRate);
    nextTelemetryClock = clock + telemetryLag;
    
    const intervalMs = 25; // 40 FPS
    
    simInterval = setInterval(() => {
        // Advance clock based on clockSpeed
        const dt = 1.0 * clockSpeed;
        clock += dt;
        
        // 1. Process Arrivals
        while (clock >= nextArrivalClock) {
            processArrival(nextArrivalClock);
            nextArrivalClock += getRandomInterarrivalTime(lambdaRate);
        }
        
        // 2. Process Telemetry Broadcasts
        if (telemetryLag > 0 && clock >= nextTelemetryClock) {
            processTelemetryUpdate();
            nextTelemetryClock += telemetryLag;
        }
        
        // 3. Process Node Server Completions
        processServerCompletions(dt);
        
        // 4. Update Particle Animations
        updateParticles(dt);
        
        // 5. Render Canvas Frame
        drawCanvas();
        
        // 6. Update Real-Time Metrics
        updateMetricsUI();
        
    }, intervalMs);
}

function stopSimulationLoop() {
    if (!isRunning) return;
    isRunning = false;
    clearInterval(simInterval);
    
    const statusText = document.getElementById("simulator-status-text");
    const indicator = document.querySelector(".pulse-indicator");
    statusText.innerText = "MOTOR DETENIDO";
    indicator.classList.remove("active");
}

// --------------------------------------------------------------------------
// CORE ALGORITHMIC LOGIC
// --------------------------------------------------------------------------
function processArrival(arrivalTime) {
    const intent = Math.random();
    const attention = 0.3 + Math.random() * 0.7;
    const confidence = 0.4 + Math.random() * 0.6;
    
    // Bimodal Urgency
    let urgency = 0.1 + Math.random() * 0.4;
    if (Math.random() < 0.25) {
        urgency = 0.75 + Math.random() * 0.2;
    }
    
    // Workload
    let workload = 0.1 + Math.random() * 0.5;
    if (Math.random() < 0.05) {
        workload = 0.85 + Math.random() * 0.15;
    }
    
    const vector = { intent, attention, confidence, urgency, workload };
    const task = {
        id: nextTaskId++,
        arrivalTime: arrivalTime,
        vector: vector,
        routedTo: null,
        startTime: null,
        completionTime: null,
        dropped: false
    };
    
    // Decide Routing Node
    let chosenNode = routeTask(task);
    task.routedTo = chosenNode.id;
    
    // Immediate telemetry update if zero lag
    if (telemetryLag === 0) {
        chosenNode.telemetryQueueLength = chosenNode.getQueueLength() + 1;
        chosenNode.lastTelemetryUpdateTime = arrivalTime;
    }
    
    // Spawn particle flow
    spawnParticle(task, chosenNode);
    
    // Put in queue or drop
    if (chosenNode.isFull()) {
        task.dropped = true;
        task.completionTime = arrivalTime;
        runningDroppedCount++;
        driftSum += 1.0;
        completedTasks.push(task);
    } else {
        chosenNode.queue.push(task);
        if (!chosenNode.activeTask) {
            startNodeProcessing(chosenNode, arrivalTime);
        }
    }
}

function routeTask(task) {
    const urgency = task.vector.urgency;
    const workload = task.vector.workload;
    
    if (activePolicy === "JSQ") {
        // JSQ: route to edge node with min telemetric queue length
        let bestEdge = edgeNodes[0];
        let minQ = bestEdge.telemetryQueueLength;
        for (let i = 1; i < edgeNodes.length; i++) {
            let q = edgeNodes[i].telemetryQueueLength;
            if (q < minQ) {
                minQ = q;
                bestEdge = edgeNodes[i];
            } else if (q === minQ) {
                if (Math.random() < 0.5) bestEdge = edgeNodes[i];
            }
        }
        return bestEdge;
        
    } else if (activePolicy === "RPR") {
        // RPR: random edge selection, but cloud-assist offload if low urgency
        if (urgency < 0.35 && Math.random() < 0.5) {
            return cloudNode;
        }
        return edgeNodes[Math.floor(Math.random() * 4)];
        
    } else if (activePolicy === "UAER") {
        // UAER: structural offloading to Cloud
        if (workload >= 0.80 || urgency < 0.30) {
            return cloudNode;
        }
        
        // Strict Edge for urgent vectors
        if (urgency >= 0.70) {
            return selectBestEdgeUAER();
        }
        
        // Intermediate dynamic decisions based on prediction
        let bestEdge = selectBestEdgeUAER();
        let predQ = predictQueueUAER(bestEdge);
        if (predQ > 15) {
            return cloudNode;
        }
        return bestEdge;
    }
    return edgeNodes[0];
}

function selectBestEdgeUAER() {
    let bestEdge = edgeNodes[0];
    let minPred = predictQueueUAER(bestEdge);
    for (let i = 1; i < edgeNodes.length; i++) {
        let pred = predictQueueUAER(edgeNodes[i]);
        if (pred < minPred) {
            minPred = pred;
            bestEdge = edgeNodes[i];
        } else if (pred === minPred) {
            if (Math.random() < 0.5) bestEdge = edgeNodes[i];
        }
    }
    return bestEdge;
}

function predictQueueUAER(node) {
    const dt = clock - node.lastTelemetryUpdateTime;
    if (dt <= 0) return node.telemetryQueueLength;
    
    // estimated lambda and mu per node
    const estimatedLambda = (lambdaRate / 4.0);
    const estimatedMu = 1.0 / 22.0; // 22ms average service time
    
    const predicted = node.telemetryQueueLength + (estimatedLambda - estimatedMu) * dt;
    return Math.max(0.0, predicted);
}

function startNodeProcessing(node, currentClock) {
    if (node.queue.length === 0) return;
    
    const task = node.queue[0]; // peek
    task.startTime = currentClock;
    
    // Service Time
    const workload = task.vector.workload;
    let serviceTime = 0.0;
    if (node.type === "Cloud") {
        serviceTime = 50.0 + node.baseService * workload; // transit + workload service
    } else {
        serviceTime = node.baseService * (1.0 + 3.0 * workload);
    }
    
    node.activeTask = task;
    node.remainingService = serviceTime;
}

function processServerCompletions(dt) {
    const allNodes = [...edgeNodes, cloudNode];
    
    allNodes.forEach(node => {
        if (node.activeTask) {
            node.remainingService -= dt;
            if (node.remainingService <= 0) {
                // Task Complete!
                const task = node.activeTask;
                task.completionTime = clock;
                
                // Accumulate stats
                runningCompletedCount++;
                if (node.type === "Cloud") {
                    runningCloudCount++;
                }
                
                const latency = task.completionTime - task.arrivalTime;
                latenciesArray.push(latency);
                
                // Drift calculation
                let drift = 0.05;
                if (node.type === "Cloud") {
                    drift = 0.20 + 0.002 * (task.startTime - task.arrivalTime);
                } else {
                    drift = 0.02 + 0.005 * (task.startTime - task.arrivalTime);
                }
                driftSum += Math.min(0.9, drift);
                
                completedTasks.push(task);
                
                // Free server & fetch next from queue
                node.queue.shift(); // remove from queue list
                node.activeTask = null;
                
                if (telemetryLag === 0) {
                    node.telemetryQueueLength = node.getQueueLength();
                    node.lastTelemetryUpdateTime = clock;
                }
                
                if (node.queue.length > 0) {
                    startNodeProcessing(node, clock);
                }
            }
        }
    });
}

function processTelemetryUpdate() {
    edgeNodes.forEach(node => {
        // Broadcast telemetry with small latency jitter
        setTimeout(() => {
            node.telemetryQueueLength = node.getQueueLength();
            node.lastTelemetryUpdateTime = clock;
        }, Math.max(0, 1 + Math.random() * 2));
    });
}

function getRandomInterarrivalTime(lambda) {
    return -Math.log(1.0 - Math.random()) / lambda;
}

// --------------------------------------------------------------------------
// VISUALIZATION CANVAS (PARTICLE SYSTEM)
// --------------------------------------------------------------------------
function spawnParticle(task, node) {
    let color = varToHex(task.vector.urgency >= 0.70 ? "--red" : "--cyan");
    if (node.type === "Cloud") {
        color = varToHex("--purple");
    }
    
    const startNode = NODE_COORDINATES.cal;
    const routerNode = NODE_COORDINATES.router;
    
    let destNode = null;
    if (node.type === "Cloud") {
        destNode = NODE_COORDINATES.cloud;
    } else {
        const edgeIdx = parseInt(node.id.split("_")[1]);
        destNode = NODE_COORDINATES.edge[edgeIdx];
    }
    
    // Particle paths: CAL -> Router -> Node
    particles.push({
        taskId: task.id,
        x: startNode.x,
        y: startNode.y,
        urgency: task.vector.urgency,
        color: color,
        dest: destNode,
        state: "to_router", // to_router, to_destination, completed, dropped
        progress: 0.0,
        speed: 0.03 + Math.random() * 0.02,
        taskRef: task
    });
}

function updateParticles(dt) {
    particles.forEach((p, idx) => {
        p.progress += p.speed * dt;
        
        if (p.state === "to_router") {
            const start = NODE_COORDINATES.cal;
            const end = NODE_COORDINATES.router;
            p.x = start.x + (end.x - start.x) * Math.min(1.0, p.progress);
            p.y = start.y + (end.y - start.y) * Math.min(1.0, p.progress);
            
            if (p.progress >= 1.0) {
                p.state = "to_destination";
                p.progress = 0.0;
            }
        } else if (p.state === "to_destination") {
            const start = NODE_COORDINATES.router;
            const end = p.dest;
            p.x = start.x + (end.x - start.x) * Math.min(1.0, p.progress);
            p.y = start.y + (end.y - start.y) * Math.min(1.0, p.progress);
            
            if (p.progress >= 1.0) {
                if (p.taskRef.dropped) {
                    p.state = "dropped";
                    p.progress = 0.0;
                    p.color = "#475569"; // dull grey
                    p.vy = 2.0; // fall down speed
                } else {
                    p.state = "completed";
                    // trigger completed burst or disappear
                    particles.splice(idx, 1);
                }
            }
        } else if (p.state === "dropped") {
            p.y += p.vy;
            p.vy += 0.1; // gravity
            if (p.y > canvas.height) {
                particles.splice(idx, 1);
            }
        }
    });
}

function drawCanvas() {
    if (!ctx) return;
    
    // Clear
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    
    // Draw connections lines
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.04)";
    
    // CAL to Router
    ctx.beginPath();
    ctx.moveTo(NODE_COORDINATES.cal.x, NODE_COORDINATES.cal.y);
    ctx.lineTo(NODE_COORDINATES.router.x, NODE_COORDINATES.router.y);
    ctx.stroke();
    
    // Router to Edges
    NODE_COORDINATES.edge.forEach(edge => {
        ctx.beginPath();
        ctx.moveTo(NODE_COORDINATES.router.x, NODE_COORDINATES.router.y);
        ctx.lineTo(edge.x, edge.y);
        ctx.stroke();
    });
    
    // Router to Cloud
    ctx.beginPath();
    ctx.moveTo(NODE_COORDINATES.router.x, NODE_COORDINATES.router.y);
    ctx.lineTo(NODE_COORDINATES.cloud.x, NODE_COORDINATES.cloud.y);
    ctx.stroke();
    
    // Draw CAL Acquisition Node
    drawGlowingCircle(NODE_COORDINATES.cal.x, NODE_COORDINATES.cal.y, 25, "--cyan", "CAL");
    
    // Draw Router Node
    drawGlowingCircle(NODE_COORDINATES.router.x, NODE_COORDINATES.router.y, 20, "--purple", "ROUTER");
    
    // Draw 4 Edge Nodes
    edgeNodes.forEach((node, idx) => {
        const coords = NODE_COORDINATES.edge[idx];
        const qLen = node.getQueueLength();
        const percent = Math.min(1.0, qLen / node.capacity);
        
        // Draw glowing slot circle
        drawGlowingCircle(coords.x, coords.y, 18, qLen > 20 ? "--red" : "--cyan", `EDGE ${idx}`);
        
        // Draw queue loading bar
        ctx.fillStyle = "rgba(255, 255, 255, 0.05)";
        ctx.fillRect(coords.x + 35, coords.y - 12, 100, 24);
        ctx.fillStyle = percent > 0.7 ? varToHex("--red") : varToHex("--cyan");
        ctx.fillRect(coords.x + 35, coords.y - 12, 100 * percent, 24);
        
        // Queue counter text
        ctx.fillStyle = "#cbd5e1";
        ctx.font = "10px Fira Code";
        ctx.fillText(`Q: ${qLen}/${node.capacity}`, coords.x + 40, coords.y + 4);
    });
    
    // Draw Cloud Node
    const qLenCloud = cloudNode.getQueueLength();
    drawGlowingCircle(NODE_COORDINATES.cloud.x, NODE_COORDINATES.cloud.y, 24, "--purple", "CLOUD CLUSTER");
    // Draw cloud stats
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px Fira Code";
    ctx.fillText(`Backlog: ${qLenCloud}`, NODE_COORDINATES.cloud.x + 35, NODE_COORDINATES.cloud.y + 4);
    
    // Draw Particles
    particles.forEach(p => {
        ctx.beginPath();
        ctx.arc(p.x, p.y, 5, 0, 2 * Math.PI);
        ctx.fillStyle = p.color;
        ctx.shadowColor = p.color;
        ctx.shadowBlur = 10;
        ctx.fill();
        ctx.shadowBlur = 0; // reset
    });
}

function drawGlowingCircle(x, y, r, cssVarName, label) {
    const hexColor = varToHex(cssVarName);
    
    // Outer Glow
    ctx.beginPath();
    ctx.arc(x, y, r + 4, 0, 2 * Math.PI);
    ctx.fillStyle = "rgba(0, 0, 0, 0.2)";
    ctx.strokeStyle = hexColor;
    ctx.lineWidth = 1;
    ctx.stroke();
    
    // Inner filled circle
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.fillStyle = "#121621";
    ctx.fill();
    ctx.strokeStyle = "rgba(255, 255, 255, 0.1)";
    ctx.stroke();
    
    // Label Text
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 9px Outfit";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label, x, y);
    ctx.textAlign = "left"; // restore
}

function varToHex(cssVarName) {
    return getComputedStyle(document.documentElement).getPropertyValue(cssVarName).trim() || "#ffffff";
}

// --------------------------------------------------------------------------
// METRICS ENGINE & INTERFACE BINDINGS
// --------------------------------------------------------------------------
function updateMetricsUI() {
    const totalProcessed = runningCompletedCount + runningDroppedCount;
    if (totalProcessed === 0) return;
    
    const compRatio = (runningCompletedCount / totalProcessed) * 100.0;
    const dropRatio = 100.0 - compRatio;
    
    // Latency metrics
    let p95 = "--";
    if (latenciesArray.length > 0) {
        const sorted = [...latenciesArray].sort((a, b) => a - b);
        p95 = sorted[Math.floor(sorted.length * 0.95)].toFixed(1);
    }
    
    // Avg drift
    const avgDrift = (driftSum / totalProcessed).toFixed(3);
    const cloudOffload = (runningCloudCount / runningCompletedCount) * 100.0 || 0.0;
    
    // Render text values
    document.getElementById("stat-latency").innerText = `${p95} ms`;
    document.getElementById("stat-completion").innerText = `${compRatio.toFixed(1)} %`;
    document.getElementById("stat-drift").innerText = avgDrift;
    document.getElementById("stat-cloud-offload").innerText = `${cloudOffload.toFixed(1)} %`;
    
    // Progress Ring Fill
    document.getElementById("completion-bar").style.width = `${compRatio}%`;
    
    // Feed chart data point
    if (nextTaskId % 30 === 0 && isRunning) {
        addChartDataPoint(clock, p95 === "--" ? 0 : parseFloat(p95), dropRatio);
    }
}

// --------------------------------------------------------------------------
// HIGH-END LIVE CHART SETUP
// --------------------------------------------------------------------------
function initChart() {
    const ctxChart = document.getElementById("latency-cdf-chart").getContext("2d");
    
    // Linear gradients
    const latencyGlow = ctxChart.createLinearGradient(0, 0, 0, 200);
    latencyGlow.addColorStop(0, "rgba(0, 240, 255, 0.2)");
    latencyGlow.addColorStop(1, "rgba(0, 240, 255, 0)");
    
    const dropGlow = ctxChart.createLinearGradient(0, 0, 0, 200);
    dropGlow.addColorStop(0, "rgba(255, 0, 85, 0.15)");
    dropGlow.addColorStop(1, "rgba(255, 0, 85, 0)");
    
    liveChart = new Chart(ctxChart, {
        type: 'line',
        data: {
            labels: [],
            datasets: [
                {
                    label: 'P95 Latency (ms)',
                    data: [],
                    borderColor: '#00f0ff',
                    backgroundColor: latencyGlow,
                    fill: true,
                    tension: 0.3,
                    borderWidth: 2,
                    yAxisID: 'y'
                },
                {
                    label: 'Task Drop Ratio (%)',
                    data: [],
                    borderColor: '#ff0055',
                    backgroundColor: dropGlow,
                    fill: true,
                    tension: 0.3,
                    borderWidth: 1.5,
                    borderDash: [5, 5],
                    yAxisID: 'y1'
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    type: 'linear',
                    title: { display: true, text: 'Reloj Virtual (ms)', color: '#94a3b8' },
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#64748b' }
                },
                y: {
                    position: 'left',
                    title: { display: true, text: 'Latencia (ms)', color: '#00f0ff' },
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#64748b' }
                },
                y1: {
                    position: 'right',
                    title: { display: true, text: 'Drop Ratio (%)', color: '#ff0055' },
                    grid: { drawOnChartArea: false },
                    ticks: { color: '#64748b' }
                }
            },
            plugins: {
                legend: {
                    labels: { color: '#cbd5e1', font: { family: 'Outfit' } }
                }
            }
        }
    });
}

function addChartDataPoint(timeValue, p95Val, dropRatioVal) {
    if (!liveChart) return;
    
    // Limit data points to prevent performance degradation
    if (liveChart.data.labels.length > 50) {
        liveChart.data.labels.shift();
        liveChart.data.datasets[0].data.shift();
        liveChart.data.datasets[1].data.shift();
    }
    
    liveChart.data.labels.push(Math.round(timeValue));
    liveChart.data.datasets[0].data.push(p95Val);
    liveChart.data.datasets[1].data.push(dropRatioVal);
    liveChart.update('none'); // silent update
}

// --------------------------------------------------------------------------
// UI ACTION INTERFACES & INPUT BINDINGS
// --------------------------------------------------------------------------
function setupUIListeners() {
    // Inputs Sliders
    const lambdaSlider = document.getElementById("lambda-rate");
    const lambdaVal = document.getElementById("lambda-val");
    lambdaSlider.addEventListener("input", (e) => {
        lambdaRate = parseFloat(e.target.value);
        lambdaVal.innerText = `${lambdaRate.toFixed(2)} tasks/ms`;
    });
    
    const tauSlider = document.getElementById("telemetry-lag");
    const tauVal = document.getElementById("tau-val");
    tauSlider.addEventListener("input", (e) => {
        telemetryLag = parseInt(e.target.value);
        tauVal.innerText = `${telemetryLag} ms`;
    });
    
    const speedSlider = document.getElementById("simulation-speed");
    const speedVal = document.getElementById("speed-val");
    speedSlider.addEventListener("input", (e) => {
        clockSpeed = parseFloat(e.target.value);
        speedVal.innerText = `${clockSpeed.toFixed(2)}x`;
    });
    
    // Active Policy Pills
    const policyRadios = document.getElementsByName("routing-policy");
    policyRadios.forEach(radio => {
        radio.addEventListener("change", (e) => {
            activePolicy = e.target.value;
            updateTheoreticalPanel();
        });
    });
    
    // Control buttons
    const btnStart = document.getElementById("btn-start");
    const btnReset = document.getElementById("btn-reset");
    
    btnStart.addEventListener("click", () => {
        if (isRunning) {
            stopSimulationLoop();
            btnStart.innerHTML = `<i class="fa-solid fa-play"></i> Iniciar Simulación`;
            btnStart.className = "btn btn-primary";
        } else {
            startSimulationLoop();
            btnStart.innerHTML = `<i class="fa-solid fa-pause"></i> Pausar Simulación`;
            btnStart.className = "btn btn-primary glow-border-btn";
        }
    });
    
    btnReset.addEventListener("click", () => {
        stopSimulationLoop();
        initSimulator();
        btnStart.innerHTML = `<i class="fa-solid fa-play"></i> Iniciar Simulación`;
        btnStart.className = "btn btn-primary";
        
        // Reset metrics
        document.getElementById("stat-latency").innerText = "-- ms";
        document.getElementById("stat-completion").innerText = "-- %";
        document.getElementById("stat-drift").innerText = "--";
        document.getElementById("stat-cloud-offload").innerText = "-- %";
        document.getElementById("completion-bar").style.width = "0%";
        
        // Reset chart
        if (liveChart) {
            liveChart.data.labels = [];
            liveChart.data.datasets[0].data = [];
            liveChart.data.datasets[1].data = [];
            liveChart.update();
        }
        
        drawCanvas();
    });
}

function updateTheoreticalPanel() {
    const activeData = THEORY_DATABASE[activePolicy];
    
    // Update Math rendering
    document.getElementById("current-math-formula").innerHTML = `$$${activeData.formula}$$`;
    document.getElementById("current-math-desc").innerHTML = activeData.desc;
    
    // Dynamically highlight active OSI layer depending on routing nature
    const layers = document.querySelectorAll(".ndia-layer");
    layers.forEach(l => l.classList.remove("active"));
    
    if (activePolicy === "JSQ" || activePolicy === "RPR") {
        // Highlighting Layer 1 (Acquisition / simple redirection)
        document.querySelector("[data-layer='1']").classList.add("active");
    } else {
        // Highlighting Layer 3 ( Rerouting ) and 2
        document.querySelector("[data-layer='3']").classList.add("active");
        document.querySelector("[data-layer='2']").classList.add("active");
    }
}

// --------------------------------------------------------------------------
// MASTER WINDOW INITIALIZATION
// --------------------------------------------------------------------------
window.addEventListener("load", () => {
    canvas = document.getElementById("network-canvas");
    ctx = canvas.getContext("2d");
    
    // Set logical internal dimensions
    canvas.width = 760;
    canvas.height = 520;
    
    initSimulator();
    initChart();
    setupUIListeners();
    updateTheoreticalPanel();
    drawCanvas();
});
