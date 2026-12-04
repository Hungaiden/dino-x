import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Compass,
  ExternalLink,
  Loader2,
  MapPin,
  Navigation,
  Route,
  Search,
  X,
} from 'lucide-react';
import {
  DEFAULT_MAP_CENTER,
  getCategories,
  getCurrentDevicePosition,
  getMapPosts,
  getPostRouteMatches,
} from '../api/client';
import { formatRelativeTime, formatShortCode } from '../utils/formatters';
import { setupVietnamMapLayers } from '../utils/leafletVietnamMap';

const createSafeTooltipNode = (text) => {
  const el = document.createElement('span');
  el.textContent = text;
  return el;
};

const makePin = (postType, selected = false) => {
  const bg = postType === 'found' ? '#0f766e' : '#dc2626';
  const size = selected ? 34 : 26;
  return L.divIcon({
    className: 'timlai-map-pin',
    html: `<div style="width:${size}px;height:${size}px;border-radius:9999px;background:${bg};color:#fff;font-weight:800;font-size:11px;display:flex;align-items:center;justify-content:center;border:3px solid #fff;box-shadow:0 3px 10px rgba(0,0,0,0.3);">${
      postType === 'found' ? 'N' : 'M'
    }</div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
};

const MapRoutePage = () => {
  const [searchParams] = useSearchParams();
  const initialPostId = searchParams.get('postId');

  const [categories, setCategories] = useState([]);
  const [postType, setPostType] = useState('all');
  const [categoryId, setCategoryId] = useState('');
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [includeOutOfRadius, setIncludeOutOfRadius] = useState(false);

  const [mapPosts, setMapPosts] = useState([]);
  const [loadingPosts, setLoadingPosts] = useState(true);
  const [mapError, setMapError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [locating, setLocating] = useState(false);
  const [gpsNotice, setGpsNotice] = useState('');

  const [selectedPost, setSelectedPost] = useState(null);
  const [routeMatches, setRouteMatches] = useState([]);
  const [loadingMatches, setLoadingMatches] = useState(false);
  const [comparedMatchId, setComparedMatchId] = useState(null);

  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markersLayerRef = useRef(null);
  const overlayLayerRef = useRef(null);
  const initialAppliedRef = useRef(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let cancelled = false;
    getCategories()
      .then((d) => {
        if (!cancelled) setCategories(Array.isArray(d) ? d : []);
      })
      .catch(() => {
        if (!cancelled) setCategories([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Init Leaflet map once
  useEffect(() => {
    if (!mapContainerRef.current || mapInstanceRef.current) return undefined;
    const map = L.map(mapContainerRef.current, {
      center: [DEFAULT_MAP_CENTER.latitude, DEFAULT_MAP_CENTER.longitude],
      zoom: 14,
    });
    setupVietnamMapLayers(map);
    markersLayerRef.current = L.layerGroup().addTo(map);
    overlayLayerRef.current = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;

    return () => {
      map.remove();
      mapInstanceRef.current = null;
      markersLayerRef.current = null;
      overlayLayerRef.current = null;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const params = {};
    if (postType !== 'all') params.post_type = postType;
    if (categoryId) params.category_id = categoryId;
    if (debouncedSearch) params.search = debouncedSearch;

    Promise.resolve()
      .then(() => {
        if (!cancelled) {
          setLoadingPosts(true);
          setMapError('');
        }
        return getMapPosts(params);
      })
      .then((res) => {
        if (cancelled) return;
        const list = res.items || [];
        setMapPosts(list);
        if (initialPostId && !initialAppliedRef.current) {
          const found = list.find((p) => p.id === initialPostId);
          if (found) {
            setSelectedPost(found);
            initialAppliedRef.current = true;
          }
        }
      })
      .catch(() => {
        if (cancelled) return;
        setMapPosts([]);
        setMapError('Không thể tải dữ liệu bản đồ. Vui lòng thử lại.');
      })
      .finally(() => {
        if (!cancelled) setLoadingPosts(false);
      });

    return () => {
      cancelled = true;
    };
  }, [postType, categoryId, debouncedSearch, initialPostId, reloadTick]);

  // Load route matches when selectedPost changes (with stale response guard)
  useEffect(() => {
    if (!selectedPost) {
      return undefined;
    }
    let cancelled = false;
    Promise.resolve()
      .then(() => {
        if (!cancelled) setLoadingMatches(true);
        return getPostRouteMatches(selectedPost.id, {
          include_out_of_radius: includeOutOfRadius,
        });
      })
      .then((res) => {
        if (!cancelled) setRouteMatches(res.matches || []);
      })
      .catch(() => {
        if (!cancelled) setRouteMatches([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingMatches(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedPost, includeOutOfRadius]);

  const handleSelectPost = (post) => {
    setSelectedPost(post);
    setComparedMatchId(null);
    if (!post) {
      setRouteMatches([]);
      setLoadingMatches(false);
    }
  };

  // Render markers
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    mapPosts.forEach((p) => {
      if (p.latitude == null || p.longitude == null) return;
      const m = L.marker([p.latitude, p.longitude], {
        icon: makePin(p.post_type, selectedPost?.id === p.id),
      });
      m.bindTooltip(
        createSafeTooltipNode(`${p.post_type === 'lost' ? '[Mất]' : '[Nhặt]'} ${p.title}`),
        {
          direction: 'top',
          offset: [0, -14],
        }
      );
      m.on('click', () => {
        setSelectedPost(p);
        setComparedMatchId(null);
      });
      m.addTo(layer);
    });
  }, [mapPosts, selectedPost]);

  // Render selected post route/circle + optional compared counterpart
  useEffect(() => {
    const map = mapInstanceRef.current;
    const overlay = overlayLayerRef.current;
    if (!map || !overlay) return;
    overlay.clearLayers();
    if (!selectedPost) return;

    const pts =
      Array.isArray(selectedPost.route_points) && selectedPost.route_points.length > 0
        ? selectedPost.route_points
        : selectedPost.latitude != null
          ? [{ order: 1, latitude: selectedPost.latitude, longitude: selectedPost.longitude }]
          : [];
    const color = selectedPost.post_type === 'found' ? '#0f766e' : '#dc2626';
    const latlngs = pts.map((pt) => [pt.latitude, pt.longitude]);

    if (latlngs.length === 1) {
      if (selectedPost.post_type === 'lost') {
        L.circle(latlngs[0], {
          radius: Number(selectedPost.radius_meters || 300),
          color,
          fillColor: color,
          fillOpacity: 0.14,
          weight: 2,
        }).addTo(overlay);
      }
      if (!comparedMatchId) {
        map.flyTo(latlngs[0], 15, { duration: 0.5 });
      }
    } else if (latlngs.length > 1) {
      L.polyline(latlngs, { color, weight: 4, dashArray: '8, 6' }).addTo(overlay);
      pts.forEach((pt, idx) => {
        L.circleMarker([pt.latitude, pt.longitude], {
          radius: 7,
          color: '#fff',
          fillColor: color,
          fillOpacity: 1,
          weight: 2,
        })
          .bindTooltip(createSafeTooltipNode(`Mốc ${idx + 1}${pt.note ? `: ${pt.note}` : ''}`))
          .addTo(overlay);
      });
      if (!comparedMatchId) {
        map.fitBounds(L.latLngBounds(latlngs), { padding: [50, 50] });
      }
    }

    if (comparedMatchId) {
      const m = routeMatches.find((r) => r.candidate_post.id === comparedMatchId);
      const cp = m?.candidate_post;
      if (cp && cp.latitude != null && cp.longitude != null) {
        const cpColor = cp.post_type === 'found' ? '#0f766e' : '#dc2626';
        const cpPts =
          Array.isArray(cp.route_points) && cp.route_points.length > 0
            ? cp.route_points
            : [{ order: 1, latitude: cp.latitude, longitude: cp.longitude }];
        const cpLatLngs = cpPts.map((pt) => [pt.latitude, pt.longitude]);
        if (cpLatLngs.length > 1) {
          L.polyline(cpLatLngs, { color: cpColor, weight: 4, dashArray: '6, 6' }).addTo(overlay);
          cpPts.forEach((pt, idx) => {
            L.circleMarker([pt.latitude, pt.longitude], {
              radius: 6,
              color: '#fff',
              fillColor: cpColor,
              fillOpacity: 1,
              weight: 2,
            })
              .bindTooltip(createSafeTooltipNode(`Đối chiếu ${idx + 1}`))
              .addTo(overlay);
          });
        } else {
          L.circle(cpLatLngs[0], {
            radius: cp.post_type === 'lost' ? Number(cp.radius_meters || 300) : 80,
            color: cpColor,
            fillColor: cpColor,
            fillOpacity: 0.2,
            weight: 3,
          }).addTo(overlay);
        }
        const bounds = L.latLngBounds([...latlngs, ...cpLatLngs]);
        map.fitBounds(bounds, { padding: [60, 60] });
      }
    }
  }, [selectedPost, comparedMatchId, routeMatches]);

  const handleLocateMe = async () => {
    setLocating(true);
    setGpsNotice('');
    try {
      const pos = await getCurrentDevicePosition();
      if (mapInstanceRef.current) {
        mapInstanceRef.current.flyTo([pos.latitude, pos.longitude], 15, { duration: 0.6 });
      }
      if (pos.isFallback) {
        setGpsNotice('Không truy cập được GPS trình duyệt — đã đưa về tọa độ trung tâm mặc định.');
      }
    } finally {
      setLocating(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-5 space-y-4">
      {/* Top Filter Bar matching Figma 1:1243 */}
      <div className="bg-white rounded-2xl border border-slate-200 p-3.5 flex flex-wrap items-center gap-3">
        <div className="inline-flex p-1 bg-slate-100 rounded-xl">
          {[
            { id: 'all', label: 'Tất cả' },
            { id: 'lost', label: 'Báo mất' },
            { id: 'found', label: 'Nhặt được' },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setPostType(tab.id)}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-bold cursor-pointer ${
                postType === tab.id
                  ? tab.id === 'lost'
                    ? 'bg-[#dc2626] text-white'
                    : 'bg-[#0f766e] text-white'
                  : 'text-[#475569]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <select
          aria-label="Lọc danh mục trên bản đồ"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
          className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-[#3e4947] bg-white"
        >
          <option value="">
            {categories.length > 0 ? `Tất cả ${categories.length} danh mục` : 'Tất cả danh mục'}
          </option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name_vi || c.name}
            </option>
          ))}
        </select>

        <div className="relative flex-1 min-w-[200px]">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#64748b]" />
          <input
            type="text"
            aria-label="Tìm khu vực, đường phố hoặc đồ vật"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm khu vực, đường phố hoặc đồ vật..."
            className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-[#0f766e]"
          />
        </div>

        <button
          type="button"
          disabled={locating}
          onClick={handleLocateMe}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] text-[#0f766e] text-xs font-bold hover:bg-[#ccfbf1] disabled:opacity-60 cursor-pointer"
        >
          {locating ? <Loader2 size={14} className="animate-spin" /> : <Navigation size={14} />}
          Vị trí của tôi
        </button>
      </div>

      {gpsNotice && (
        <div className="px-4 py-2.5 rounded-2xl bg-amber-50 border border-amber-200 text-xs font-semibold text-amber-900 flex items-center justify-between gap-2">
          <span>{gpsNotice}</span>
          <button
            type="button"
            onClick={() => setGpsNotice('')}
            aria-label="Đóng thông báo GPS"
            className="text-amber-700 hover:opacity-75 cursor-pointer"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {mapError && (
        <div className="px-4 py-3 rounded-2xl bg-red-50 border border-red-200 text-xs font-bold text-[#dc2626] flex items-center justify-between gap-2">
          <span>{mapError}</span>
          <button
            type="button"
            onClick={() => setReloadTick((t) => t + 1)}
            className="px-3 py-1 rounded-lg bg-[#dc2626] text-white cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      )}

      {/* Main Map + Right Route Matching Drawer */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 relative bg-white rounded-3xl border border-slate-200 overflow-hidden shadow-sm">
          <div ref={mapContainerRef} className="w-full h-[380px] sm:h-[500px] lg:h-[640px]" />

          {/* Floating Map Legend */}
          <div className="absolute bottom-4 left-4 z-20 bg-white/95 backdrop-blur-xs rounded-2xl border border-slate-200 px-3.5 py-2.5 shadow-md text-[11px] space-y-1">
            <div className="font-extrabold text-[#0d1c2e] uppercase tracking-wider text-[10px]">
              Chú giải bản đồ ({mapPosts.length} ghim)
            </div>
            <div className="flex items-center gap-2 text-[#475569]">
              <span className="w-3 h-3 rounded-full bg-[#dc2626] inline-block" /> Báo mất (M) &amp;
              lộ trình
            </div>
            <div className="flex items-center gap-2 text-[#475569]">
              <span className="w-3 h-3 rounded-full bg-[#0f766e] inline-block" /> Nhặt được (N)
            </div>
          </div>

          {loadingPosts && (
            <div className="absolute top-4 right-4 z-20 bg-white px-3 py-1.5 rounded-xl shadow text-xs font-semibold text-[#0f766e] flex items-center gap-1.5">
              <Loader2 size={14} className="animate-spin" /> Đang tải ghim...
            </div>
          )}
        </div>

        {/* Right Panel */}
        <div className="lg:col-span-4 bg-white rounded-3xl border border-slate-200 p-5 space-y-4 lg:max-h-[640px] lg:overflow-y-auto">
          {!selectedPost ? (
            <div className="py-10 text-center space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-[#f0fdfa] text-[#0f766e] flex items-center justify-center mx-auto">
                <Compass size={24} />
              </div>
              <h2 className="text-base font-extrabold text-[#0d1c2e]">
                Chọn 1 ghim trên bản đồ
              </h2>
              <p className="text-xs text-[#64748b] leading-relaxed">
                Nhấn vào bất kỳ điểm Mất (Đỏ) hoặc Nhặt (Xanh) nào để bung lộ trình và chạy thuật
                toán đối chiếu vuông góc tìm bài đối ứng trong khu vực.
              </p>

              {mapPosts.length > 0 && (
                <div className="pt-4 border-t border-slate-100 text-left space-y-2">
                  <div className="text-[11px] font-extrabold uppercase text-[#64748b]">
                    Tin gần đây có tọa độ:
                  </div>
                  {mapPosts.slice(0, 5).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => handleSelectPost(p)}
                      className="w-full p-2.5 rounded-xl border border-slate-200 hover:border-[#0f766e] text-left flex items-center gap-2.5 cursor-pointer"
                    >
                      <span
                        className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                          p.post_type === 'lost' ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                        }`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-bold text-[#0d1c2e] truncate">{p.title}</div>
                        <div className="text-[11px] text-[#64748b] truncate">
                          {p.location_name || 'Có tọa độ GPS'}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="space-y-2.5 pb-4 border-b border-slate-100">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[11px] font-extrabold uppercase text-white ${
                        selectedPost.post_type === 'lost' ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                      }`}
                    >
                      {selectedPost.post_type === 'lost' ? 'Báo mất' : 'Nhặt được'}
                    </span>
                    <span className="text-xs font-bold text-[#64748b]">
                      {formatShortCode(selectedPost.id)}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleSelectPost(null)}
                    aria-label="Đóng chi tiết ghim đang chọn"
                    className="p-1 rounded-lg text-[#64748b] hover:text-[#0d1c2e] hover:bg-slate-100 cursor-pointer"
                  >
                    <X size={16} />
                  </button>
                </div>

                <h2 className="text-base font-extrabold text-[#0d1c2e] leading-snug">
                  {selectedPost.title}
                </h2>

                <div className="text-xs text-[#475569] space-y-1">
                  <div className="flex items-center gap-1.5">
                    <Route size={13} className="text-[#0f766e]" />
                    {selectedPost.post_type === 'lost'
                      ? `Lộ trình ${selectedPost.route_points?.length || 1} điểm • Hành lang ${Math.round(selectedPost.radius_meters || 300)}m`
                      : 'Vị trí nhặt được (1 điểm)'}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <MapPin size={13} className="text-[#64748b]" />
                    {selectedPost.location_name || 'Chưa có địa chỉ chữ'}
                  </div>
                </div>

                <Link
                  to={`/posts/${selectedPost.id}`}
                  className="inline-flex items-center gap-1.5 mt-1 px-3.5 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold"
                >
                  Xem chi tiết tin <ExternalLink size={13} />
                </Link>
              </div>

              {/* Counterpart Route Matches */}
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-extrabold uppercase tracking-wide text-[#0d1c2e]">
                    Bài đối ứng khớp lộ trình ({routeMatches.length})
                  </h3>
                  <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#64748b] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeOutOfRadius}
                      onChange={(e) => setIncludeOutOfRadius(e.target.checked)}
                    />
                    Hiện ngoài bán kính
                  </label>
                </div>

                {loadingMatches ? (
                  <div className="py-8 flex justify-center">
                    <Loader2 size={20} className="animate-spin text-[#0f766e]" />
                  </div>
                ) : routeMatches.length === 0 ? (
                  <div className="p-4 rounded-xl bg-slate-50 text-xs text-[#64748b] text-center">
                    Không có bài đối ứng nào nằm trong hành lang bán kính này. Thử tích “Hiện ngoài
                    bán kính”.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {routeMatches.map((m) => {
                      const cp = m.candidate_post;
                      const isCompared = comparedMatchId === cp.id;
                      return (
                        <div
                          key={cp.id}
                          className={`p-3 rounded-2xl border space-y-2 transition-colors ${
                            isCompared
                              ? 'border-[#0f766e] bg-[#f0fdfa]'
                              : 'border-slate-200 bg-white'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 text-[11px]">
                            <span
                              className={`font-extrabold ${
                                m.is_location_matched ? 'text-[#0f766e]' : 'text-amber-600'
                              }`}
                            >
                              Cách lộ trình {Math.round(m.distance_meters)}m
                            </span>
                            <span className="text-[#64748b]">
                              {formatRelativeTime(cp.created_at)}
                            </span>
                          </div>

                          <Link
                            to={`/posts/${cp.id}`}
                            className="block text-xs font-bold text-[#0d1c2e] hover:text-[#0f766e] line-clamp-2"
                          >
                            {cp.title}
                          </Link>

                          <div className="flex items-center justify-between gap-2 pt-1">
                            <span className="text-[11px] text-[#64748b] truncate">
                              {cp.category_name || 'Đồ vật'}
                            </span>
                            <button
                              type="button"
                              onClick={() => setComparedMatchId(isCompared ? null : cp.id)}
                              className="px-2.5 py-1 rounded-lg bg-[#eff4ff] text-[#0d1c2e] text-[11px] font-bold hover:bg-[#e6eeff] cursor-pointer"
                            >
                              {isCompared ? 'Đang so trên bản đồ' : 'So trên bản đồ'}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default MapRoutePage;
