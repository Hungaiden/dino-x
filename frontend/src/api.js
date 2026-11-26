import axios from 'axios';

const api = axios.create({
  baseURL: 'http://localhost:8000/api',
});

export const getCategories = async () => {
  const response = await api.get('/categories');
  return response.data;
};

export const createPost = async (formData) => {
  const response = await api.post('/posts', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });
  return response.data;
};

// AI Detection APIs
export const getDetectionStats = async () => {
  const response = await api.get('/detection/stats');
  return response.data;
};

export const getDetectionFeed = async (params = {}) => {
  const response = await api.get('/detection/feed', { params });
  return response.data;
};

export const getPostDetectionStatus = async (postId) => {
  const response = await api.get(`/detection/status/${postId}`);
  return response.data;
};

export const triggerPostDetection = async (postId, forceReprocess = false) => {
  const response = await api.post(`/detection/process-post/${postId}?run_async=false&force_reprocess=${forceReprocess}`);
  return response.data;
};

export const triggerBackfill = async (limit = 5, forceReprocess = false) => {
  const response = await api.post(`/detection/backfill?limit=${limit}&force_reprocess=${forceReprocess}`);
  return response.data;
};

// AI Embedding APIs (CLIP ViT-B/32)
export const getEmbeddingStats = async () => {
  const response = await api.get('/embeddings/stats');
  return response.data;
};

export const triggerEmbeddingBackfill = async (limit = 200, forceRecompute = false) => {
  const response = await api.post(`/embeddings/backfill?limit=${limit}&force_recompute=${forceRecompute}`);
  return response.data;
};

export const triggerSingleEmbedding = async (objectId, forceRecompute = false) => {
  const response = await api.post(`/embeddings/generate/${objectId}?force_recompute=${forceRecompute}`);
  return response.data;
};

// AI Object Matching APIs (Nhóm A — 5 Thuật Toán Ghép Đa Ảnh từ Vector L2 CLIP)
export const getMatchingStats = async () => {
  const response = await api.get('/matching/stats');
  return response.data;
};

export const triggerPostMatching = async (
  postId,
  topK = 10,
  minScore = 0.3,
  algorithm = 'greedy_bipartite'
) => {
  const response = await api.post(
    `/matching/post/${postId}?top_k=${topK}&min_score=${minScore}&algorithm=${algorithm}`
  );
  return response.data;
};

export const triggerMatchingBackfill = async (
  limitPosts = 200,
  topK = 10,
  minScore = 0.3,
  algorithm = 'greedy_bipartite'
) => {
  const response = await api.post(
    `/matching/backfill?limit_posts=${limitPosts}&top_k=${topK}&min_score=${minScore}&algorithm=${algorithm}`
  );
  return response.data;
};

export const getPostMatches = async (
  postId,
  minScore = 0.0,
  limit = 20,
  algorithm = 'greedy_bipartite'
) => {
  const response = await api.get(`/matching/post/${postId}`, {
    params: { min_score: minScore, limit, algorithm },
  });
  return response.data;
};

export const updateMatchStatus = async (matchId, status) => {
  const response = await api.patch(`/matching/${matchId}/status`, { status });
  return response.data;
};

export const evaluateGroundTruths = async (
  algorithm = 'greedy_bipartite',
  combo = 'full_model',
  split = 'all'
) => {
  const response = await api.get('/matching/evaluate', {
    params: { algorithm, combo, split },
  });
  return response.data;
};

export default api;
