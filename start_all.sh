#!/bin/bash
# Script to start both backend and frontend

# Bật backend ngầm
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000 &
BACKEND_PID=$!

# Bật frontend
cd ../frontend
npm run dev &
FRONTEND_PID=$!

# Bắt tín hiệu Ctrl+C để tắt cả hai
trap "kill $BACKEND_PID $FRONTEND_PID" SIGINT

wait
