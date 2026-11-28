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
  algorithm = 'greedy_bipartite_bonus'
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
  algorithm = 'greedy_bipartite_bonus'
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
  algorithm = 'greedy_bipartite_bonus'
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
  algorithm = 'greedy_bipartite_bonus',
  combo = 'full_model'
) => {
  const response = await api.get('/matching/evaluate', {
    params: { algorithm, combo },
  });
  return response.data;
};

// ============================================================================
// Geolocation, Map & Point-to-Segment Route Matching APIs
// ============================================================================

export const DEFAULT_MAP_CENTER = {
  latitude: 21.0045,
  longitude: 105.8431,
  label: 'Khu vực trung tâm mặc định (ĐH Bách Khoa)',
};

/**
 * Lấy vị trí GPS hiện tại của thiết bị đúng 1 lần duy nhất (getCurrentPosition).
 * Tuyệt đối không dùng watchPosition. Nếu người dùng từ chối quyền GPS, trả về tọa độ mặc định.
 */
export const getCurrentDevicePosition = () =>
  new Promise((resolve) => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      resolve({
        latitude: DEFAULT_MAP_CENTER.latitude,
        longitude: DEFAULT_MAP_CENTER.longitude,
        isFallback: true,
        reason: 'Trình duyệt không hỗ trợ Geolocation API.',
      });
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        resolve({
          latitude: Number(position.coords.latitude.toFixed(6)),
          longitude: Number(position.coords.longitude.toFixed(6)),
          accuracy: position.coords.accuracy,
          isFallback: false,
        });
      },
      (err) => {
        resolve({
          latitude: DEFAULT_MAP_CENTER.latitude,
          longitude: DEFAULT_MAP_CENTER.longitude,
          isFallback: true,
          reason: err?.message || 'Người dùng từ chối cấp quyền vị trí GPS.',
        });
      },
      {
        enableHighAccuracy: true,
        timeout: 8000,
        maximumAge: 60000,
      }
    );
  });

/**
 * Gọi OpenStreetMap Nominatim Reverse Geocoding API để chuyển tọa độ (lat, lng)
 * thành địa chỉ văn bản tiếng Việt (tên địa điểm, đường, Phường/Xã, Quận/Huyện).
 */
export const reverseGeocode = async (latitude, longitude, signal = undefined) => {
  try {
    const response = await axios.get('https://nominatim.openstreetmap.org/reverse', {
      params: {
        format: 'jsonv2',
        lat: latitude,
        lon: longitude,
        'accept-language': 'vi',
        addressdetails: 1,
      },
      signal,
      timeout: 6000,
    });

    const data = response.data || {};
    const addr = data.address || {};

    const poi =
      data.name ||
      addr.amenity ||
      addr.building ||
      addr.university ||
      addr.school ||
      addr.shop ||
      addr.office ||
      '';
    const roadPart = [addr.house_number, addr.road].filter(Boolean).join(' ');
    const wardPart = addr.suburb || addr.quarter || addr.neighbourhood || addr.village || '';
    const districtPart =
      addr.city_district || addr.district || addr.county || addr.town || '';
    const cityPart = addr.city || addr.state || addr.province || '';

    const parts = [];
    if (poi && poi !== roadPart) parts.push(poi);
    if (roadPart) parts.push(roadPart);
    if (wardPart) parts.push(wardPart);
    if (districtPart) parts.push(districtPart);
    if (cityPart) parts.push(cityPart);

    const formatted =
      parts.length > 0
        ? parts.join(', ')
        : data.display_name || `${Number(latitude).toFixed(5)}, ${Number(longitude).toFixed(5)}`;

    return {
      addressText: formatted,
      rawDisplayName: data.display_name || formatted,
      address: addr,
    };
  } catch (err) {
    if (axios.isCancel?.(err) || err?.name === 'CanceledError') {
      return null;
    }
    return {
      addressText: `${Number(latitude).toFixed(5)}, ${Number(longitude).toFixed(5)}`,
      rawDisplayName: '',
      address: {},
      isFallback: true,
    };
  }
};

export const getMapPosts = async (params = {}) => {
  const response = await api.get('/posts/map', { params });
  return response.data;
};

export const updatePostLocation = async (postId, payload) => {
  const response = await api.put(`/posts/${postId}/location`, payload);
  return response.data;
};

export const getPostRouteMatches = async (postId, params = {}) => {
  const response = await api.get(`/posts/${postId}/route-matches`, { params });
  return response.data;
};

export default api;
