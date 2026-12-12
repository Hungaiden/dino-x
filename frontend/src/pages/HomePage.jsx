import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowRight, CheckCircle2, Cpu, Handshake, Layers, LayoutGrid, LockKeyhole,
  Map, MapPin, Plus, ScanLine, Search, ShieldCheck, Upload, Users, WandSparkles,
} from 'lucide-react';
import { getCategories, listPosts } from '../api/client';
import PostCard from '../components/PostCard';
import './home-page.css';

const steps = [
  [Upload, 'Đăng tin', 'Tạo tin báo mất hoặc nhặt được kèm ảnh, mô tả, địa điểm và thời gian.'],
  [Cpu, 'AI đối chiếu', 'Hệ thống phân tích hình ảnh, thông tin giấy tờ và lộ trình để gợi ý bài phù hợp.'],
  [ShieldCheck, 'Xác minh hai chiều', 'Hai bên kiểm tra thông tin và đặc điểm của đồ vật trước khi xác nhận.'],
  [Handshake, 'Trao trả an toàn', 'Sau khi xác nhận, hai bên có thể liên hệ để thống nhất cách nhận trả.'],
];

const features = [
  [WandSparkles, 'AI gợi ý khớp thông minh', 'Kết hợp hình ảnh, danh mục, địa điểm và thời gian để tìm tin liên quan.'],
  [ScanLine, 'OCR giấy tờ', 'Nhận dạng dữ liệu trên ảnh thẻ để hỗ trợ đối chiếu định danh.'],
  [LockKeyhole, 'Bảo mật thông tin liên hệ', 'Thông tin liên hệ chỉ hiển thị khi hai bên xác nhận khớp.'],
  [MapPin, 'Lọc theo lộ trình và bản đồ', 'Tìm bài đăng gần vị trí hoặc đường đi liên quan.'],
  [Users, 'Kết nối cộng đồng', 'Người mất và người nhặt có thể tìm thấy bài đăng của nhau.'],
  [ShieldCheck, 'Quy trình xác minh rõ ràng', 'Theo dõi tiến trình từ lúc gửi yêu cầu đến khi hoàn tất bàn giao.'],
];

const types = [['all', 'Tất cả'], ['lost', 'Báo mất'], ['found', 'Nhặt được']];

function InfoCards({ entries, className }) {
  return (
    <div className={className}>
      {entries.map(([Icon, title, description]) => (
        <article className="home-info" key={title}>
          <span className="home-icon"><Icon size={25} aria-hidden="true" /></span>
          <div><h3>{title}</h3><p>{description}</p></div>
        </article>
      ))}
    </div>
  );
}

function MapPreview() {
  return (
    <div className="home-map">
      <div aria-hidden="true" className="home-map-pattern">
        <MapPin className="home-map-pin home-map-pin--one" />
        <MapPin className="home-map-pin home-map-pin--two" />
        <MapPin className="home-map-pin home-map-pin--three" />
        <MapPin className="home-map-pin home-map-pin--four" />
      </div>
      <Link className="home-button home-button--light" to="/map"><Map size={17} /> Xem trên bản đồ</Link>
    </div>
  );
}

function HomeContent() {
  const navigate = useNavigate();
  const [categories, setCategories] = useState([]);
  const [type, setType] = useState('all');
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState('active');
  const [query, setQuery] = useState('');
  const [activeTotal, setActiveTotal] = useState(null);
  const [resolved, setResolved] = useState([]);
  const [preview, setPreview] = useState(null);
  const requestKey = [type, category, status].join('|');

  useEffect(() => {
    let active = true;
    getCategories().then((data) => {
      if (active && Array.isArray(data)) setCategories(data);
    }).catch(() => {});
    listPosts({ status: 'resolved', limit: 2 }).then((data) => {
      if (active) setResolved(data.items ?? []);
    }).catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    listPosts({
      status,
      limit: 3,
      post_type: type === 'all' ? undefined : type,
      category_id: category || undefined,
    }).then((data) => {
      if (!active) return;
      setPreview({ key: requestKey, posts: data.items ?? [] });
      if (type === 'all' && !category && status === 'active') setActiveTotal(data.total ?? null);
    }).catch(() => {
      if (active) setPreview({ key: requestKey, error: true, posts: [] });
    });
    return () => { active = false; };
  }, [type, category, status, requestKey]);

  const feedParams = new URLSearchParams();
  if (type !== 'all') feedParams.set('type', type);
  if (category) feedParams.set('category', category);
  if (status !== 'active') feedParams.set('status', status);
  if (query.trim()) feedParams.set('q', query.trim());
  const feedUrl = feedParams.size ? `/feed?${feedParams}` : '/feed';
  const currentPreview = preview?.key === requestKey ? preview : null;

  return (
    <div className="home-page">
      <section className="home-hero">
        <div className="home-hero-copy">
          <h1>Nơi đồ thất lạc có<br /> cơ hội <span>trở về.</span></h1>
          <p>Đăng tin mất đồ, đăng tin nhặt được. TìmLại đối chiếu hình ảnh và lộ trình để kết nối người mất với người nhặt.</p>
          <div className="home-actions">
            <Link to="/posts/new?type=lost" className="home-button home-button--lost"><Search size={19} /> Tôi bị mất đồ</Link>
            <Link to="/posts/new?type=found" className="home-button home-button--light"><Handshake size={19} /> Tôi nhặt được đồ</Link>
          </div>
          <ul className="home-hero-notes">
            <li><CheckCircle2 size={16} /> AI đối chiếu đa tín hiệu</li>
            <li><CheckCircle2 size={16} /> Xác minh hai chiều</li>
            <li><CheckCircle2 size={16} /> Trao trả an toàn</li>
          </ul>
        </div>
      </section>

      <section id="cach-hoat-dong" className="home-section">
        <h2>Cách hoạt động</h2>
        <p>Quy trình từ lúc đăng tin đến khi đồ thất lạc trở về với chủ nhân.</p>
        <InfoCards entries={steps} className="home-steps" />
      </section>

      <section className="home-section">
        <h2>Tại sao chọn TìmLại?</h2>
        <InfoCards entries={features} className="home-features" />
      </section>

      <section className="home-stats" aria-label="TìmLại bằng những con số">
        <h2>TìmLại<br /> bằng những con số</h2>
        <div><LayoutGrid size={25} /><strong>{categories.length || '—'}</strong><span>danh mục đồ vật</span></div>
        <div><Layers size={25} /><strong>{activeTotal?.toLocaleString('vi-VN') ?? '—'}</strong><span>tin đang hoạt động</span></div>
        <div><Cpu size={25} /><span>AI đối chiếu<br /> đa tín hiệu</span></div>
        <div><ShieldCheck size={25} /><span>Xác minh<br /> hai chiều</span></div>
      </section>

      <section className="home-section">
        <div className="home-section-heading">
          <div><h2>Khám phá Bảng tin TìmLại</h2><p>Xem bài đăng mới và tìm kiếm theo nhu cầu.</p></div>
          <Link to="/feed">Xem tất cả tin <ArrowRight size={16} /></Link>
        </div>
        <div className="home-feed">
          <div>
            <div className="home-filters">
              <div className="home-tabs" aria-label="Loại bài đăng">
                {types.map(([value, label]) => (
                  <button type="button" aria-pressed={type === value} key={value} onClick={() => setType(value)}>{label}</button>
                ))}
              </div>
              <form className="home-search" role="search" onSubmit={(event) => { event.preventDefault(); navigate(feedUrl); }}>
                <input aria-label="Tìm trên bảng tin" placeholder="Tìm ví, điện thoại, thẻ sinh viên…" value={query} onChange={(event) => setQuery(event.target.value)} />
                <button type="submit" aria-label="Tìm kiếm"><Search size={18} /></button>
              </form>
              <select aria-label="Trạng thái bài đăng" value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="active">Đang tìm kiếm</option>
                <option value="resolved">Đã trả đồ</option>
              </select>
            </div>
            <div className="home-categories" aria-label="Danh mục bài đăng">
              <button type="button" aria-pressed={!category} onClick={() => setCategory('')}>Tất cả danh mục</button>
              {categories.map((item) => (
                <button type="button" aria-pressed={category === item.id} key={item.id} onClick={() => setCategory(item.id)}>{item.name_vi || item.name}</button>
              ))}
            </div>
            {currentPreview?.posts.length > 0 ? (
              <div className="home-posts">{currentPreview.posts.map((post) => <PostCard key={post.id} post={post} />)}</div>
            ) : (
              <p className="home-feed-status" role="status">
                {!currentPreview ? 'Đang tải bảng tin…' : currentPreview.error ? 'Chưa tải được bài đăng. Bạn có thể thử lại từ bảng tin.' : 'Chưa có bài đăng phù hợp.'}
              </p>
            )}
          </div>
          <MapPreview />
        </div>
      </section>

      {resolved.length > 0 && (
        <section className="home-section">
          <div className="home-section-heading">
            <div><h2>Đồ thất lạc đã được trao trả</h2><p>Các bài đăng đã hoàn tất nhận trả trên TìmLại.</p></div>
            <Link to="/feed?status=resolved">Xem thêm <ArrowRight size={16} /></Link>
          </div>
          <div className="home-resolved">
            {resolved.map((post) => (
              <Link to={`/posts/${post.id}`} key={post.id}>
                <span className="home-icon"><CheckCircle2 size={23} /></span>
                <span><strong>{post.title}</strong><small>Đã trao trả thành công</small></span>
                <ArrowRight size={18} />
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="home-cta">
        <h2>Bắt đầu ngay hôm nay,<br /> để nhiều đồ thất lạc được trở về!</h2>
        <p>Đăng tin chỉ trong vài bước và kết nối với cộng đồng TìmLại.</p>
        <Link to="/posts/new" className="home-button home-button--light"><Plus size={19} /> Đăng tin mới ngay</Link>
      </section>
    </div>
  );
}

export default function HomePage() {
  const { search } = useLocation();
  const filters = new URLSearchParams(search);
  return ['type', 'category', 'status', 'q', 'page'].some((name) => filters.has(name))
    ? <Navigate to={`/feed${search}`} replace />
    : <HomeContent />;
}
