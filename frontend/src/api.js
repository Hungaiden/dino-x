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

export default api;
