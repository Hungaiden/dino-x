import L from 'leaflet';

// Màu nước biển chuẩn của OpenStreetMap raster tiles (#aad3df)
const OSM_OCEAN_COLOR = '#aad3df';

/**
 * Cấu hình bản đồ nền chuẩn tiếng Việt và lớp phủ chủ quyền biển đảo Việt Nam
 * (Quần đảo Hoàng Sa - TP. Đà Nẵng & Quần đảo Trường Sa - Tỉnh Khánh Hòa).
 * Che toàn bộ nhãn chữ nước ngoài và đường bao bất hợp pháp trên nền tile gốc ở khu vực Biển Đông.
 */
export const setupVietnamMapLayers = (map) => {
  if (!map) return;

  if (map.attributionControl) {
    map.attributionControl.setPrefix('Leaflet');
  }

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19,
  }).addTo(map);

  // Pane che nhãn ngoại ngữ trên vùng nước Biển Đông (nằm ngay trên tilePane z-index 200)
  if (!map.getPane('vietnamOceanMaskPane')) {
    const maskPane = map.createPane('vietnamOceanMaskPane');
    maskPane.style.zIndex = '220';
    maskPane.style.pointerEvents = 'none';
  }

  // Pane hiển thị nhãn quần đảo Hoàng Sa & Trường Sa của Việt Nam (nằm dưới marker bài đăng)
  if (!map.getPane('vietnamIslandsPane')) {
    const islandsPane = map.createPane('vietnamIslandsPane');
    islandsPane.style.zIndex = '320';
    islandsPane.style.pointerEvents = 'none';
  }

  // 1. Lớp phủ đồng màu nước biển (#aad3df) xóa sạch nhãn chữ Hán và 3 khung tím trên Biển Đông
  const eastSeaMaskPolygon = [
    [17.55, 110.5],
    [17.55, 118.5],
    [12.2, 118.5],
    [11.5, 116.8],
    [7.4, 115.8],
    [7.4, 110.8],
    [12.0, 110.5],
  ];

  L.polygon(eastSeaMaskPolygon, {
    pane: 'vietnamOceanMaskPane',
    stroke: false,
    fill: true,
    fillColor: OSM_OCEAN_COLOR,
    fillOpacity: 1.0,
    interactive: false,
  }).addTo(map);

  // 2. Vùng quần đảo Hoàng Sa (TP. Đà Nẵng, Việt Nam)
  const hoangSaZone = [
    [17.15, 111.1],
    [17.15, 112.9],
    [15.65, 112.8],
    [15.65, 111.0],
  ];
  L.polygon(hoangSaZone, {
    pane: 'vietnamIslandsPane',
    color: '#b91c1c',
    weight: 1.5,
    opacity: 0.55,
    dashArray: '5, 5',
    fill: true,
    fillColor: '#fecaca',
    fillOpacity: 0.12,
    interactive: false,
  }).addTo(map);

  // Các đảo tiêu biểu thuộc Quần đảo Hoàng Sa
  const hoangSaIslands = [
    { coords: [16.532, 111.615], name: 'Đảo Hoàng Sa' },
    { coords: [16.835, 112.338], name: 'Đảo Phú Lâm' },
    { coords: [15.785, 111.205], name: 'Đảo Tri Tôn' },
    { coords: [16.67, 112.73], name: 'Đảo Linh Côn' },
  ];
  hoangSaIslands.forEach((isl) => {
    L.circleMarker(isl.coords, {
      pane: 'vietnamIslandsPane',
      radius: 2.5,
      color: '#991b1b',
      fillColor: '#dc2626',
      fillOpacity: 0.85,
      weight: 1,
      interactive: false,
    }).addTo(map);
  });

  // Nhãn Quần đảo Hoàng Sa (Việt Nam)
  L.marker([16.45, 111.95], {
    pane: 'vietnamIslandsPane',
    interactive: false,
    icon: L.divIcon({
      className: 'vn-sovereignty-label',
      html: `
        <div style="
          text-align: center;
          white-space: nowrap;
          color: #7f1d1d;
          font-weight: 800;
          font-size: 11px;
          line-height: 1.25;
          text-shadow: -1px -1px 0 #fff, 1px -1px 0 #fff, -1px 1px 0 #fff, 1px 1px 0 #fff, 0 0 4px #fff;
          pointer-events: none;
        ">
          ★ Quần đảo Hoàng Sa<br/>
          <span style="font-size: 10px; font-weight: 700; color: #991b1b;">(TP. Đà Nẵng - Việt Nam)</span>
        </div>
      `,
      iconSize: [160, 32],
      iconAnchor: [80, 16],
    }),
  }).addTo(map);

  // 3. Vùng quần đảo Trường Sa (Tỉnh Khánh Hòa, Việt Nam)
  const truongSaZone = [
    [11.65, 111.8],
    [11.65, 115.9],
    [8.1, 115.6],
    [8.1, 111.5],
  ];
  L.polygon(truongSaZone, {
    pane: 'vietnamIslandsPane',
    color: '#b91c1c',
    weight: 1.5,
    opacity: 0.55,
    dashArray: '5, 5',
    fill: true,
    fillColor: '#fecaca',
    fillOpacity: 0.12,
    interactive: false,
  }).addTo(map);

  // Các đảo tiêu biểu thuộc Quần đảo Trường Sa
  const truongSaIslands = [
    { coords: [8.644, 111.919], name: 'Đảo Trường Sa Lớn' },
    { coords: [11.429, 114.331], name: 'Đảo Song Tử Tây' },
    { coords: [10.181, 114.365], name: 'Đảo Nam Yết' },
    { coords: [9.887, 114.329], name: 'Đảo Sinh Tồn' },
    { coords: [8.85, 114.65], name: 'Đảo Tiên Nữ' },
  ];
  truongSaIslands.forEach((isl) => {
    L.circleMarker(isl.coords, {
      pane: 'vietnamIslandsPane',
      radius: 2.5,
      color: '#991b1b',
      fillColor: '#dc2626',
      fillOpacity: 0.85,
      weight: 1,
      interactive: false,
    }).addTo(map);
  });

  // Nhãn Quần đảo Trường Sa (Việt Nam)
  L.marker([9.95, 113.75], {
    pane: 'vietnamIslandsPane',
    interactive: false,
    icon: L.divIcon({
      className: 'vn-sovereignty-label',
      html: `
        <div style="
          text-align: center;
          white-space: nowrap;
          color: #7f1d1d;
          font-weight: 800;
          font-size: 11px;
          line-height: 1.25;
          text-shadow: -1px -1px 0 #fff, 1px -1px 0 #fff, -1px 1px 0 #fff, 1px 1px 0 #fff, 0 0 4px #fff;
          pointer-events: none;
        ">
          ★ Quần đảo Trường Sa<br/>
          <span style="font-size: 10px; font-weight: 700; color: #991b1b;">(Tỉnh Khánh Hòa - Việt Nam)</span>
        </div>
      `,
      iconSize: [170, 32],
      iconAnchor: [85, 16],
    }),
  }).addTo(map);

  // 4. Nhãn BIỂN ĐÔNG
  L.marker([13.6, 113.2], {
    pane: 'vietnamIslandsPane',
    interactive: false,
    icon: L.divIcon({
      className: 'vn-east-sea-label',
      html: `
        <div style="
          text-align: center;
          white-space: nowrap;
          color: #1e40af;
          opacity: 0.75;
          font-weight: 800;
          font-style: italic;
          letter-spacing: 2px;
          font-size: 12px;
          text-shadow: 0 0 4px rgba(255,255,255,0.8);
          pointer-events: none;
        ">
          BIỂN ĐÔNG
        </div>
      `,
      iconSize: [120, 20],
      iconAnchor: [60, 10],
    }),
  }).addTo(map);
};
