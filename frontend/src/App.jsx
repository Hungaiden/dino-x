import React from 'react';
import CreatePostForm from './components/CreatePostForm';

function App() {
  return (
    <div className="min-h-screen bg-gray-50 py-10">
      <header className="text-center mb-10">
        <h1 className="text-4xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-blue-600 to-indigo-600">
          Lost & Found System
        </h1>
        <p className="text-gray-500 mt-2 font-medium">Hệ thống tìm kiếm đồ thất lạc thông minh bằng AI</p>
      </header>
      
      <main>
        <CreatePostForm />
      </main>
    </div>
  );
}

export default App;
