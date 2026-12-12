import { Handshake, ShieldCheck, Sparkles, Zap } from 'lucide-react';

const loginObjects = [
  ['backpack', 79, 21, 25, -12],
  ['phone', 22, 40, 24, 13],
  ['keys', 12, 68, 18, -16],
  ['card', 64, 34, 22, 12],
  ['passport', 85, 59, 23, -12],
  ['wallet', 64, 77, 22, 10],
];

const registerObjects = [
  ['backpack', 50, 15, 24, -7],
  ['phone', 22, 28, 20, 8],
  ['keys', 13, 57, 17, -10],
  ['card', 80, 27, 21, 9],
  ['passport', 88, 55, 20, -8],
  ['wallet', 79, 80, 21, 7],
];

const AuthShowcaseVisual = ({ mode }) => {
  const login = mode === 'login';
  const objects = login ? loginObjects : registerObjects;
  const benefits = login
    ? [
        [Zap, 'Ghép nối nhanh chóng'],
        [ShieldCheck, 'Xác minh minh bạch'],
        [Handshake, 'Trao trả an toàn'],
      ]
    : [
        [Zap, 'Đăng ký nhanh chóng', 'Tạo tài khoản chỉ trong vài bước.'],
        [Sparkles, 'Gợi ý đối chiếu thông minh', 'AI hỗ trợ tìm các bài đăng tương đồng.'],
        [ShieldCheck, 'Bảo vệ thông tin liên hệ', 'Liên hệ được hiển thị khi hai bên cùng xác nhận.'],
      ];

  return (
    <aside className="auth-story">
      <div className="auth-story-copy">
        <p className="auth-eyebrow"><ShieldCheck size={19} aria-hidden="true" />
          {login ? 'Hệ thống tìm đồ và trao trả đồ thất lạc' : 'Nền tảng kết nối trao trả tin cậy'}
        </p>
        <h2>{login ? 'Giúp đồ thất lạc' : 'Tạo tài khoản để bắt đầu'}
          <span>{login ? 'tìm lại đường về nhà.' : 'hành trình tìm lại.'}</span>
        </h2>
        <p className="auth-intro">
          {login
            ? 'Kết nối cộng đồng để tìm kiếm, xác minh và trao trả đồ thất lạc nhanh chóng, an toàn.'
            : 'Đăng ký để khai báo đồ thất lạc, kết nối với người nhặt được và xác minh trước khi trao trả.'}
        </p>
      </div>
      <ul className="auth-benefits">
        {benefits.map(([Icon, title, description]) => (
          <li key={title}>
            <span className="auth-benefit-icon"><Icon size={26} aria-hidden="true" /></span>
            <div><strong>{title}</strong>{description && <p>{description}</p>}</div>
          </li>
        ))}
      </ul>
      <div className="auth-scene" aria-hidden="true">
        <div className="auth-platform" />
        <div className="auth-orbit" />
        <div className="auth-orbit auth-orbit--rise" />
        {objects.map(([name, x, y, width, angle], index) => (
          <img
            key={name}
            alt=""
            className="auth-object"
            src={`/auth-art/${name}.webp`}
            style={{ '--x': `${x}%`, '--y': `${y}%`, '--width': `${width}%`, '--angle': `${angle}deg`, '--delay': `${index * -1.15}s`, '--duration': `${6 + index * .5}s` }}
          />
        ))}
        <img className="auth-emblem" alt="" src={`/auth-art/${login ? 'pin' : 'shield'}.webp`} />
        <Sparkles className="auth-spark auth-spark--top" />
        <Sparkles className="auth-spark auth-spark--right" />
      </div>
    </aside>
  );
};

export default AuthShowcaseVisual;
