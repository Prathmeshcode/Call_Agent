# -*- coding: utf-8 -*-
"""
demo_page.py - Live Voice Call Simulator Dashboard
Provides an in-browser microphone and Web Audio interface to talk to the Gemini Voice Agent.
"""

DEMO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI Voice Agent - Live Simulator</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;700&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-base: #0B0F19;
            --bg-surface: rgba(22, 28, 45, 0.7);
            --bg-card: rgba(30, 41, 59, 0.4);
            --primary: #8B5CF6;
            --primary-glow: rgba(139, 92, 246, 0.15);
            --primary-active: #7C3AED;
            --accent-green: #10B981;
            --accent-red: #EF4444;
            --text-main: #F3F4F6;
            --text-muted: #9CA3AF;
            --border: rgba(255, 255, 255, 0.08);
            --glow-green: rgba(16, 185, 129, 0.2);
            --glow-red: rgba(239, 68, 68, 0.2);
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Outfit', sans-serif;
            background-color: var(--bg-base);
            color: var(--text-main);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            overflow-x: hidden;
            background-image: 
                radial-gradient(at 10% 20%, rgba(139, 92, 246, 0.08) 0px, transparent 50%),
                radial-gradient(at 90% 80%, rgba(16, 185, 129, 0.05) 0px, transparent 50%);
        }

        header {
            padding: 1.5rem 2rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border);
            backdrop-filter: blur(10px);
            background-color: rgba(11, 15, 25, 0.8);
            position: sticky;
            top: 0;
            z-index: 50;
        }

        .logo {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            font-size: 1.25rem;
            font-weight: 700;
            letter-spacing: -0.025em;
            background: linear-gradient(135deg, #fff 30%, var(--primary) 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .logo-icon {
            color: var(--primary);
            font-size: 1.5rem;
            animation: pulse-slow 3s infinite ease-in-out;
        }

        .header-links {
            display: flex;
            gap: 1rem;
        }

        .btn-nav {
            padding: 0.5rem 1rem;
            border-radius: 9999px;
            font-size: 0.875rem;
            font-weight: 600;
            color: var(--text-muted);
            text-decoration: none;
            border: 1px solid transparent;
            transition: all 0.2s ease;
        }

        .btn-nav:hover {
            color: var(--text-main);
            background-color: rgba(255, 255, 255, 0.05);
        }

        .btn-nav.active {
            color: var(--primary);
            background-color: var(--primary-glow);
            border-color: rgba(139, 92, 246, 0.3);
        }

        main {
            flex: 1;
            padding: 2rem;
            max-width: 1400px;
            margin: 0 auto;
            width: 100%;
            display: grid;
            grid-template-columns: 1fr 380px;
            gap: 2rem;
        }

        @media (max-width: 1024px) {
            main {
                grid-template-columns: 1fr;
            }
        }

        .panel {
            background: var(--bg-surface);
            border: 1px solid var(--border);
            border-radius: 20px;
            backdrop-filter: blur(16px);
            padding: 1.5rem;
            display: flex;
            flex-direction: column;
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.3);
        }

        .console-panel {
            height: 700px;
        }

        .status-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 1rem;
            border-bottom: 1px solid var(--border);
            margin-bottom: 1rem;
        }

        .status-indicator {
            display: flex;
            align-items: center;
            gap: 0.5rem;
            font-size: 0.9rem;
            font-weight: 600;
        }

        .status-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            background-color: var(--text-muted);
            box-shadow: 0 0 8px var(--text-muted);
            transition: all 0.3s ease;
        }

        .status-dot.disconnected {
            background-color: var(--accent-red);
            box-shadow: 0 0 10px var(--accent-red);
        }

        .status-dot.connecting {
            background-color: #F59E0B;
            box-shadow: 0 0 10px #F59E0B;
            animation: pulse-slow 1s infinite alternate;
        }

        .status-dot.connected {
            background-color: var(--accent-green);
            box-shadow: 0 0 12px var(--accent-green);
        }

        .voice-viz-container {
            flex: 1;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            min-height: 250px;
            position: relative;
            background: var(--bg-card);
            border-radius: 16px;
            border: 1px solid var(--border);
            margin-bottom: 1.5rem;
            overflow: hidden;
        }

        #visualizer {
            width: 100%;
            height: 150px;
            display: block;
        }

        .call-controls {
            display: flex;
            gap: 1rem;
            justify-content: center;
            margin-bottom: 1.5rem;
        }

        .btn-call {
            padding: 1rem 2rem;
            border-radius: 9999px;
            font-size: 1.1rem;
            font-weight: 700;
            border: none;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 0.75rem;
            transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
            box-shadow: 0 4px 15px rgba(0, 0, 0, 0.2);
        }

        .btn-start {
            background-color: var(--accent-green);
            color: #fff;
        }

        .btn-start:hover {
            background-color: #059669;
            transform: translateY(-2px);
            box-shadow: 0 6px 20px var(--glow-green);
        }

        .btn-hangup {
            background-color: var(--accent-red);
            color: #fff;
        }

        .btn-hangup:hover {
            background-color: #DC2626;
            transform: translateY(-2px);
            box-shadow: 0 6px 20px var(--glow-red);
        }

        .btn-call:disabled {
            opacity: 0.4;
            cursor: not-allowed;
            transform: none !important;
            box-shadow: none !important;
        }

        .transcript-container {
            flex: 1.5;
            display: flex;
            flex-direction: column;
            border: 1px solid var(--border);
            background: rgba(15, 23, 42, 0.3);
            border-radius: 16px;
            padding: 1rem;
            overflow: hidden;
        }

        .transcript-title {
            font-size: 0.9rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-muted);
            margin-bottom: 0.75rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .transcript-messages {
            flex: 1;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            gap: 1rem;
            padding-right: 0.5rem;
        }

        .transcript-messages::-webkit-scrollbar {
            width: 6px;
        }

        .transcript-messages::-webkit-scrollbar-thumb {
            background-color: rgba(255, 255, 255, 0.1);
            border-radius: 3px;
        }

        .bubble {
            max-width: 80%;
            padding: 0.85rem 1.1rem;
            border-radius: 16px;
            line-height: 1.45;
            font-size: 0.95rem;
            animation: slide-up 0.3s cubic-bezier(0.16, 1, 0.3, 1);
        }

        .bubble.user {
            align-self: flex-end;
            background-color: var(--primary);
            color: white;
            border-bottom-right-radius: 4px;
        }

        .bubble.agent {
            align-self: flex-start;
            background-color: rgba(255, 255, 255, 0.07);
            color: var(--text-main);
            border-bottom-left-radius: 4px;
            border: 1px solid var(--border);
        }

        .bubble.system {
            align-self: center;
            background-color: rgba(245, 158, 11, 0.1);
            color: #F59E0B;
            border: 1px solid rgba(245, 158, 11, 0.2);
            font-size: 0.85rem;
            font-family: 'JetBrains Mono', monospace;
            border-radius: 8px;
            text-align: center;
            max-width: 100%;
        }

        .sidebar {
            display: flex;
            flex-direction: column;
            gap: 1.5rem;
        }

        .widget-title {
            font-size: 0.95rem;
            font-weight: 700;
            margin-bottom: 0.75rem;
            color: white;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        .widget-card {
            background: rgba(30, 41, 59, 0.3);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 1.25rem;
        }

        .input-group {
            margin-bottom: 1rem;
        }

        .input-group:last-child {
            margin-bottom: 0;
        }

        label {
            display: block;
            font-size: 0.8rem;
            color: var(--text-muted);
            margin-bottom: 0.35rem;
            font-weight: 600;
        }

        .text-input, select {
            width: 100%;
            background-color: rgba(15, 23, 42, 0.6);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 0.6rem 0.75rem;
            color: white;
            font-family: inherit;
            font-size: 0.9rem;
            transition: all 0.2s;
        }

        .text-input:focus, select:focus {
            outline: none;
            border-color: var(--primary);
            box-shadow: 0 0 0 2px var(--primary-glow);
        }

        .help-list {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
        }

        .help-item {
            font-size: 0.85rem;
            padding: 0.6rem;
            border-radius: 8px;
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid transparent;
            cursor: pointer;
            transition: all 0.2s;
            color: var(--text-muted);
        }

        .help-item:hover {
            color: white;
            background: rgba(139, 92, 246, 0.1);
            border-color: rgba(139, 92, 246, 0.2);
        }

        .waveform-decoration {
            display: flex;
            align-items: center;
            gap: 3px;
            height: 20px;
        }

        .waveform-bar {
            width: 3px;
            height: 100%;
            background-color: var(--primary);
            border-radius: 9999px;
            animation: wave 1.2s ease-in-out infinite;
        }

        .waveform-bar:nth-child(2) { animation-delay: 0.15s; }
        .waveform-bar:nth-child(3) { animation-delay: 0.3s; }
        .waveform-bar:nth-child(4) { animation-delay: 0.45s; }

        @keyframes wave {
            0%, 100% { transform: scaleY(0.3); }
            50% { transform: scaleY(1); }
        }

        @keyframes pulse-slow {
            0%, 100% { opacity: 0.8; transform: scale(1); }
            50% { opacity: 1; transform: scale(1.05); }
        }

        @keyframes slide-up {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }

        .console-logs {
            background-color: rgba(11, 15, 25, 0.9);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 0.75rem;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.75rem;
            height: 150px;
            overflow-y: auto;
            margin-top: 1rem;
            color: #818CF8;
            box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.5);
        }

        .log-entry {
            margin-bottom: 0.25rem;
            line-height: 1.4;
            white-space: pre-wrap;
        }

        .log-entry.error { color: var(--accent-red); }
        .log-entry.success { color: var(--accent-green); }
        .log-entry.system { color: var(--text-muted); }
    </style>
</head>
<body>

    <header>
        <div class="logo">
            <span class="logo-icon">📞</span>
            <span>AI Call Agent — Live Portal</span>
        </div>
        <div class="header-links">
            <a href="/dashboard" class="btn-nav">System Dashboard</a>
            <a href="/demo" class="btn-nav active">Voice Simulator</a>
        </div>
    </header>

    <main>
        <!-- Center Panel: The Live Simulator -->
        <div class="panel console-panel">
            <div class="status-bar">
                <div class="status-indicator">
                    <div id="status-dot" class="status-dot"></div>
                    <span id="status-text">DISCONNECTED</span>
                </div>
                <div id="wave-loader" class="waveform-decoration" style="display: none;">
                    <div class="waveform-bar"></div>
                    <div class="waveform-bar"></div>
                    <div class="waveform-bar"></div>
                    <div class="waveform-bar"></div>
                </div>
            </div>

            <!-- Visualization Circle -->
            <div class="voice-viz-container">
                <canvas id="visualizer"></canvas>
                <div id="overlay-text" style="position: absolute; font-size: 0.9rem; color: var(--text-muted); font-weight: 600;">
                    Click "Start Simulator Call" to speak
                </div>
            </div>

            <!-- Call Controls -->
            <div class="call-controls">
                <button id="btn-start" class="btn-call btn-start">
                    <span>📞</span> Start Simulator Call
                </button>
                <button id="btn-hangup" class="btn-call btn-hangup" style="display: none;">
                    <span>🛑</span> Hang Up
                </button>
            </div>

            <!-- Transcript Bubble Logs -->
            <div class="transcript-container">
                <div class="transcript-title">
                    <span>Live Conversation Transcript</span>
                    <span style="font-size: 0.75rem; font-family: monospace; color: var(--primary);" id="lat-display"></span>
                </div>
                <div id="transcript-messages" class="transcript-messages">
                    <div class="bubble system">Welcome to the Live Simulator. Start a call to begin pair testing the voice model.</div>
                </div>
                <!-- Chat fallback input -->
                <div class="chat-input-wrapper" style="display: flex; gap: 0.5rem; margin-top: 0.75rem; border-top: 1px solid var(--border); padding-top: 0.75rem;">
                    <input type="text" id="chat-fallback-input" class="text-input" placeholder="Type your message here (Fallback)..." style="flex: 1; width: auto; height: 38px;" disabled>
                    <button id="btn-send-chat" style="background: var(--primary); border: none; color: white; padding: 0 1rem; border-radius: 8px; font-weight: 600; cursor: pointer; display: flex; align-items: center; justify-content: center; height: 38px;" disabled>Send</button>
                </div>
            </div>
        </div>

        <!-- Sidebar Panel: Settings & Tools -->
        <div class="sidebar">
            <!-- Connection Configuration -->
            <div class="widget-card">
                <div class="widget-title">⚙️ Connection Settings</div>
                
                <div class="input-group">
                    <label for="admin-token">Admin Security Token</label>
                    <input type="text" id="admin-token" class="text-input" placeholder="Token required for handshake">
                </div>

                <div class="input-group">
                    <label for="input-source">Select Microphone</label>
                    <select id="input-source">
                        <option value="">Default Microphone</option>
                    </select>
                </div>
            </div>

            <!-- Suggested Interactions -->
            <div class="widget-card">
                <div class="widget-title">💡 Suggestion Prompts</div>
                <p style="font-size: 0.8rem; color: var(--text-muted); margin-bottom: 0.75rem;">
                    Try asking these to verify database queries & integrations:
                </p>
                <div class="help-list">
                    <div class="help-item" onclick="sayHelp(this)">"Hi! I want to check details for property number 526."</div>
                    <div class="help-item" onclick="sayHelp(this)">"Search for property in municipality AMC owned by Prathmesh."</div>
                    <div class="help-item" onclick="sayHelp(this)">"Can you tell me the balance amount due for my property?"</div>
                    <div class="help-item" onclick="sayHelp(this)">"I want to escalate this call to an officer."</div>
                </div>
            </div>

            <!-- Low level debugging log -->
            <div class="widget-card" style="flex: 1; display: flex; flex-direction: column;">
                <div class="widget-title">🖥️ Debug Console Logs</div>
                <div id="console-logs" class="console-logs"></div>
            </div>
        </div>
    </main>

    <script>
        // Pre-fill Admin Token from localStorage, query params, or default config
        let voiceProvider = null;
        let recognition = null;
        let isSpeaking = false;
        let recognitionRunning = false;
        let voices = [];
        let activeUtterances = []; // Prevent garbage collection of SpeechSynthesisUtterance

        if ('speechSynthesis' in window) {
            voices = window.speechSynthesis.getVoices();
            window.speechSynthesis.onvoiceschanged = () => {
                voices = window.speechSynthesis.getVoices();
            };
        }

        // Initialize Speech Recognition if supported
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRecognition) {
            recognition = new SpeechRecognition();
            recognition.continuous = true;
            recognition.interimResults = false;
            recognition.lang = 'en-US';
            
            recognition.onstart = () => {
                recognitionRunning = true;
                debugLog("Browser Speech Recognition listening...", 'success');
            };
            
            recognition.onresult = (event) => {
                if (isSpeaking) return;
                const last = event.results.length - 1;
                const text = event.results[last][0].transcript.trim();
                
                if (text && webSocket && webSocket.readyState === WebSocket.OPEN) {
                    debugLog(`User: "${text}"`, 'system');
                    webSocket.send(JSON.stringify({
                        event: "text",
                        text: text
                    }));
                }
            };
            
            recognition.onerror = (e) => {
                if (e.error !== 'no-speech') {
                    debugLog("Speech Recognition error: " + e.error, 'error');
                }
            };
            
            recognition.onend = () => {
                recognitionRunning = false;
                if (webSocket && webSocket.readyState === WebSocket.OPEN && voiceProvider === 'groq' && !isSpeaking) {
                    if (!recognitionRunning) {
                        try { recognition.start(); } catch(err) {}
                    }
                }
            };
        }

        // Browser Text-To-Speech (TTS)
        function speakText(text) {
            if (!('speechSynthesis' in window)) {
                debugLog("⚠️ Browser does not support Speech Synthesis", 'error');
                return;
            }
            
            window.speechSynthesis.cancel();
            isSpeaking = true;
            
            if (recognition && recognitionRunning) {
                try { recognition.abort(); } catch(e) {}
            }
            
            const utterance = new SpeechSynthesisUtterance(text);
            activeUtterances.push(utterance); // Prevent GC
            
            const cleanUp = () => {
                const idx = activeUtterances.indexOf(utterance);
                if (idx > -1) {
                    activeUtterances.splice(idx, 1);
                }
            };
            
            const preferredVoice = voices.find(v => v.name.includes("Google US English") || v.name.includes("Natural") || v.lang.startsWith("en-US"));
            if (preferredVoice) {
                utterance.voice = preferredVoice;
            }
            
            utterance.onend = () => {
                cleanUp();
                isSpeaking = false;
                if (webSocket && webSocket.readyState === WebSocket.OPEN && voiceProvider === 'groq') {
                    if (!recognitionRunning) {
                        try { recognition.start(); } catch(e) {}
                    }
                }
            };
            
            utterance.onerror = (e) => {
                cleanUp();
                isSpeaking = false;
                if (webSocket && webSocket.readyState === WebSocket.OPEN && voiceProvider === 'groq') {
                    if (!recognitionRunning) {
                        try { recognition.start(); } catch(err) {}
                    }
                }
            };
            
            window.speechSynthesis.speak(utterance);
        }
        const urlParams = new URLSearchParams(window.location.search);
        const urlToken = urlParams.get('token');
        if (urlToken) {
            localStorage.setItem('admin_token', urlToken);
        }
        
        const defaultAdminToken = "";
        document.getElementById('admin-token').value = localStorage.getItem('admin_token') || defaultAdminToken;

        document.getElementById('admin-token').addEventListener('input', (e) => {
            localStorage.setItem('admin_token', e.target.value);
        });

        // Debug Log function
        const consoleLogs = document.getElementById('console-logs');
        function debugLog(msg, type='system') {
            const entry = document.createElement('div');
            entry.className = `log-entry ${type}`;
            const time = new Date().toLocaleTimeString();
            entry.innerText = `[${time}] ${msg}`;
            consoleLogs.appendChild(entry);
            consoleLogs.scrollTop = consoleLogs.scrollHeight;
        }

        // --- ULAW ENCODER / DECODER & RESAMPLING ---
        // G.711 mu-law table initialization
        const ULAW_TO_PCM = new Int16Array(256);
        for (let i = 0; i < 256; i++) {
            let u_val = ~i;
            let sign = (u_val & 0x80);
            let exponent = (u_val >> 4) & 0x07;
            let mantissa = u_val & 0x0F;
            let sample = (mantissa << 3) + 132;
            sample <<= exponent;
            sample -= 132;
            ULAW_TO_PCM[i] = sign ? -sample : sample;
        }

        function linear2ulaw(sample) {
            let sign = (sample < 0) ? 0x80 : 0;
            if (sample < 0) sample = -sample;
            if (sample > 32635) sample = 32635;
            sample += 128;
            let exponent = 7;
            for (let expMask = 0x4000; (sample & expMask) === 0; expMask >>= 1) {
                exponent--;
            }
            let mantissa = (sample >> (exponent + 3)) & 0x0F;
            let ulaw = ~(sign | (exponent << 4) | mantissa) & 0xFF;
            return ulaw;
        }

        function downsample(buffer, inputSampleRate, outputSampleRate) {
            if (inputSampleRate === outputSampleRate) return buffer;
            const sampleRateRatio = inputSampleRate / outputSampleRate;
            const newLength = Math.round(buffer.length / sampleRateRatio);
            const result = new Float32Array(newLength);
            let offsetResult = 0;
            let offsetBuffer = 0;
            while (offsetResult < result.length) {
                const nextOffsetBuffer = Math.round((offsetResult + 1) * sampleRateRatio);
                let accum = 0, count = 0;
                for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i++) {
                    accum += buffer[i];
                    count++;
                }
                result[offsetResult] = count > 0 ? accum / count : 0;
                offsetBuffer = nextOffsetBuffer;
                offsetResult++;
            }
            return result;
        }

        // --- Web Audio Pipeline Variables ---
        let audioContext = null;
        let micStream = null;
        let micSource = null;
        let scriptProcessor = null;
        let webSocket = null;
        let analyser = null;
        
        let activeSources = [];
        let nextPlaybackTime = 0;
        
        const btnStart = document.getElementById('btn-start');
        const btnHangup = document.getElementById('btn-hangup');
        const statusDot = document.getElementById('status-dot');
        const statusText = document.getElementById('status-text');
        const waveLoader = document.getElementById('wave-loader');
        const overlayText = document.getElementById('overlay-text');
        const transcriptContainer = document.getElementById('transcript-messages');
        
        const chatInput = document.getElementById('chat-fallback-input');
        const btnSendChat = document.getElementById('btn-send-chat');

        function sendChatMessage() {
            const text = chatInput.value.trim();
            if (text && webSocket && webSocket.readyState === WebSocket.OPEN) {
                webSocket.send(JSON.stringify({
                    event: "text",
                    text: text
                }));
                chatInput.value = '';
                debugLog(`Sent typed text: "${text}"`, 'system');
            }
        }

        chatInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                sendChatMessage();
            }
        });

        btnSendChat.addEventListener('click', sendChatMessage);

        // Suggestion helper
        function sayHelp(el) {
            const text = el.innerText.replace(/"/g, "").replace(/^Hi!\s*/i, "").trim();
            debugLog(`Suggestion clicked: "${text}"`, 'system');
            
            if (webSocket && webSocket.readyState === WebSocket.OPEN) {
                webSocket.send(JSON.stringify({
                    event: "text",
                    text: text
                }));
            } else {
                alert("Please start the simulator call first before using suggestions.");
            }
        }

        // Retrieve available microphones
        async function loadMicrophones() {
            try {
                const devices = await navigator.mediaDevices.enumerateDevices();
                const micSelect = document.getElementById('input-source');
                micSelect.innerHTML = '<option value="">Default Microphone</option>';
                devices.forEach(d => {
                    if (d.kind === 'audioinput') {
                        const opt = document.createElement('option');
                        opt.value = d.deviceId;
                        opt.innerText = d.label || `Microphone (${d.deviceId.slice(0,5)}...)`;
                        micSelect.appendChild(opt);
                    }
                });
            } catch(e) {
                debugLog("Microphone enumeration failed: " + e.message, 'error');
            }
        }
        
        // Request permissions early to list devices
        navigator.mediaDevices.getUserMedia({ audio: true }).then(() => {
            loadMicrophones();
        }).catch(e => {
            debugLog("Microphone access denied: " + e.message, 'error');
        });

        // Update UI helper
        function updateStatus(state, label) {
            statusDot.className = 'status-dot ' + state;
            statusText.innerText = label.toUpperCase();
            if (state === 'connected') {
                btnStart.style.display = 'none';
                btnHangup.style.display = 'inline-flex';
                waveLoader.style.display = 'flex';
                overlayText.style.display = 'none';
            } else if (state === 'disconnected') {
                btnStart.style.display = 'inline-flex';
                btnHangup.style.display = 'none';
                waveLoader.style.display = 'none';
                overlayText.style.display = 'block';
            } else {
                btnStart.disabled = true;
                btnHangup.style.display = 'none';
                waveLoader.style.display = 'none';
            }
        }

        // Add transcripts
        function addTranscriptBubble(role, text) {
            const lastBubble = transcriptContainer.lastElementChild;
            if (lastBubble && lastBubble.classList.contains('bubble') && lastBubble.classList.contains(role) && !lastBubble.classList.contains('system')) {
                if (role === 'agent' && text.length > lastBubble.innerText.length) {
                    lastBubble.innerText = text;
                } else if (role === 'user') {
                    lastBubble.innerText = text;
                } else {
                    createNewBubble(role, text);
                }
            } else {
                createNewBubble(role, text);
            }
        }

        function createNewBubble(role, text) {
            const bubble = document.createElement('div');
            bubble.className = `bubble ${role}`;
            bubble.innerText = text;
            transcriptContainer.appendChild(bubble);
            transcriptContainer.scrollTop = transcriptContainer.scrollHeight;
        }

        // Visualizer animation
        let animationFrameId = null;
        function drawVisualizer() {
            if (!analyser) return;
            const canvas = document.getElementById('visualizer');
            const ctx = canvas.getContext('2d');
            const bufferLength = analyser.frequencyBinCount;
            const dataArray = new Uint8Array(bufferLength);
            
            if (canvas.width !== canvas.parentNode.clientWidth) {
                canvas.width = canvas.parentNode.clientWidth;
                canvas.height = canvas.parentNode.clientHeight || 150;
            }

            const draw = () => {
                animationFrameId = requestAnimationFrame(draw);
                analyser.getByteTimeDomainData(dataArray);

                ctx.fillStyle = '#1E293B';
                ctx.fillRect(0, 0, canvas.width, canvas.height);

                ctx.lineWidth = 3;
                ctx.strokeStyle = '#8B5CF6';
                ctx.beginPath();

                const sliceWidth = canvas.width * 1.0 / bufferLength;
                let x = 0;

                for (let i = 0; i < bufferLength; i++) {
                    const v = dataArray[i] / 128.0;
                    const y = v * canvas.height / 2;

                    if (i === 0) {
                        ctx.moveTo(x, y);
                    } else {
                        ctx.lineTo(x, y);
                    }

                    x += sliceWidth;
                }

                ctx.lineTo(canvas.width, canvas.height / 2);
                ctx.stroke();
            };
            draw();
        }

        // Audio Queue scheduler for model voice playback
        function playReceivedAudioChunk(floatPCM) {
            if (!audioContext) return;
            
            const buffer = audioContext.createBuffer(1, floatPCM.length, 8000);
            buffer.getChannelData(0).set(floatPCM);
            
            const source = audioContext.createBufferSource();
            source.buffer = buffer;
            source.connect(audioContext.destination);
            
            const now = audioContext.currentTime;
            if (nextPlaybackTime < now) {
                nextPlaybackTime = now + 0.05;
            }
            
            source.start(nextPlaybackTime);
            nextPlaybackTime += buffer.duration;
            
            source.onended = () => {
                const idx = activeSources.indexOf(source);
                if (idx > -1) activeSources.splice(idx, 1);
            };
            activeSources.push(source);
        }

        function clearAudioQueue() {
            activeSources.forEach(s => {
                try { s.stop(); } catch(e) {}
            });
            activeSources = [];
            nextPlaybackTime = 0;
            debugLog("Agent speech playback cleared (Echo suppression triggered)", 'system');
        }

        // Start call connection
        btnStart.addEventListener('click', async () => {
            btnStart.disabled = true;
            updateStatus('connecting', 'Connecting...');
            
            chatInput.disabled = false;
            btnSendChat.disabled = false;
            
            const token = document.getElementById('admin-token').value.trim();
            const micId = document.getElementById('input-source').value;
            
            const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsUrl = `${wsProtocol}//${window.location.host}/media-stream?token=${encodeURIComponent(token)}`;
            
            debugLog(`Connecting WebSocket to ${wsUrl.split('?')[0]}`, 'system');
            
            webSocket = new WebSocket(wsUrl);
            
            webSocket.onopen = async () => {
                debugLog("WebSocket connection opened successfully", 'success');
                
                // Send Start event packet (mimics Twilio)
                const startPacket = {
                    event: "start",
                    start: {
                        streamSid: `web-stream-${Date.now()}`,
                        callSid: `web-call-${Date.now()}`,
                        caller_phone: "WebDemoUser"
                    }
                };
                webSocket.send(JSON.stringify(startPacket));
                debugLog(`Sent start handshake: streamSid=${startPacket.start.streamSid}`, 'system');
            };

            const setupAudioStream = async () => {
                audioContext = new (window.AudioContext || window.webkitAudioContext)();
                analyser = audioContext.createAnalyser();
                analyser.fftSize = 254;
                
                const constraints = {
                    audio: {
                        echoCancellation: true,
                        noiseSuppression: true,
                        channelCount: 1
                    }
                };
                if (micId) {
                    constraints.audio.deviceId = { exact: micId };
                }
                
                try {
                    micStream = await navigator.mediaDevices.getUserMedia(constraints);
                    micSource = audioContext.createMediaStreamSource(micStream);
                    
                    micSource.connect(analyser);
                    drawVisualizer();
                    
                    scriptProcessor = audioContext.createScriptProcessor(4096, 1, 1);
                    
                    const inputSampleRate = audioContext.sampleRate;
                    scriptProcessor.onaudioprocess = (e) => {
                        if (!webSocket || webSocket.readyState !== WebSocket.OPEN) return;
                        
                        const inputData = e.inputBuffer.getChannelData(0);
                        const samples8k = downsample(inputData, inputSampleRate, 8000);
                        
                        const ulaw = new Uint8Array(samples8k.length);
                        for (let i = 0; i < samples8k.length; i++) {
                            let s = Math.max(-1, Math.min(1, samples8k[i]));
                            let val16 = s < 0 ? s * 0x8000 : s * 0x7FFF;
                            ulaw[i] = linear2ulaw(val16);
                        }
                        
                        let binary = "";
                        const len = ulaw.byteLength;
                        for (let i = 0; i < len; i++) {
                            binary += String.fromCharCode(ulaw[i]);
                        }
                        const b64 = btoa(binary);
                        
                        webSocket.send(JSON.stringify({
                            event: "media",
                            media: {
                                payload: b64
                            }
                        }));
                    };
                    
                    micSource.connect(scriptProcessor);
                    scriptProcessor.connect(audioContext.destination);
                    debugLog("Microphone streaming active (8kHz u-law)", 'success');
                    updateStatus('connected', 'Connected');
                    createNewBubble('system', 'Call active. Say "Hello" or ask about property records.');
                    
                } catch(e) {
                    debugLog("Failed to bind microphone: " + e.message, 'error');
                    hangup();
                }
            };
            
            webSocket.onmessage = (msg) => {
                try {
                    const packet = JSON.parse(msg.data);
                    
                    if (packet.event === "setup") {
                        voiceProvider = packet.provider;
                        debugLog(`Voice Provider initialized: ${voiceProvider}`, 'success');
                        
                        if (voiceProvider === 'groq') {
                            updateStatus('connected', 'Connected (Groq)');
                            createNewBubble('system', 'Call active. Browser Speech Recognition enabled.');
                            if (recognition && !recognitionRunning) {
                                try { recognition.start(); } catch(e) {}
                            }
                        } else {
                            setupAudioStream();
                        }
                    } else if (packet.event === "media") {
                        const binary = atob(packet.media.payload);
                        const length = binary.length;
                        const ulaw = new Uint8Array(length);
                        for (let i = 0; i < length; i++) {
                            ulaw[i] = binary.charCodeAt(i);
                        }
                        
                        const floatPCM = new Float32Array(length);
                        for (let i = 0; i < length; i++) {
                            floatPCM[i] = ULAW_TO_PCM[ulaw[i]] / 32768.0;
                        }
                        
                        playReceivedAudioChunk(floatPCM);
                        
                    } else if (packet.event === "clear") {
                        clearAudioQueue();
                        
                    } else if (packet.event === "transcript") {
                        addTranscriptBubble(packet.role, packet.text);
                        
                    } else if (packet.event === "text") {
                        speakText(packet.text);
                        
                    } else if (packet.event === "typing") {
                        statusText.innerText = "AGENT TYPING...";
                        statusDot.className = 'status-dot connecting';
                        
                    } else if (packet.event === "speaking") {
                        statusText.innerText = "AGENT SPEAKING";
                        statusDot.className = 'status-dot connected';
                    }
                } catch(err) {
                    debugLog("Error processing WebSocket packet: " + err.message, 'error');
                }
            };
            
            webSocket.onclose = (ev) => {
                debugLog(`WebSocket connection closed: code=${ev.code} reason=${ev.reason}`, 'system');
                hangup();
            };
            
            webSocket.onerror = (err) => {
                debugLog("WebSocket error encountered", 'error');
                hangup();
            };
        });

        // Hangup call
        function hangup() {
            updateStatus('disconnected', 'Disconnected');
            btnStart.disabled = false;
            
            chatInput.disabled = true;
            btnSendChat.disabled = true;
            chatInput.value = "";
            activeUtterances = [];
            
            if (recognition && recognitionRunning) {
                try { recognition.stop(); } catch(e) {}
            }
            if ('speechSynthesis' in window) {
                try { window.speechSynthesis.cancel(); } catch(e) {}
            }
            isSpeaking = false;
            
            if (animationFrameId) {
                cancelAnimationFrame(animationFrameId);
                animationFrameId = null;
            }
            
            if (webSocket) {
                try { webSocket.close(); } catch(e) {}
                webSocket = null;
            }
            
            if (scriptProcessor) {
                try { scriptProcessor.disconnect(); } catch(e) {}
                scriptProcessor = null;
            }
            
            if (micSource) {
                try { micSource.disconnect(); } catch(e) {}
                micSource = null;
            }
            
            if (micStream) {
                micStream.getTracks().forEach(track => track.stop());
                micStream = null;
            }
            
            clearAudioQueue();
            
            if (audioContext) {
                try { audioContext.close(); } catch(e) {}
                audioContext = null;
            }
            
            analyser = null;
            debugLog("Call ended and audio resources released", 'system');
            createNewBubble('system', 'Call ended.');
        }

        btnHangup.addEventListener('click', hangup);
    </script>
</body>
</html>
"""
