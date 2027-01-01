// index.css 必须先于 App 引入：它有 .procedo-designer * 全局重置（margin/padding 归零），
// 同特异性规则「后注入者胜」——form-designer.css 的 .fd-item 等规则要排在它后面才生效
// （index.css 写在最后会把表单设计器的内边距/间距全部打掉，样式看起来像丢了）
import './index.css'
import React from 'react'
import ReactDOM from 'react-dom/client'
import { configureDesigner } from './config'
import App from './App'
import { DevErrorBoundary } from './components/DevErrorBoundary'

// 仓库开发态显式开编辑(包缺省 readonly——宿主嵌入的安全默认,review P0-1)
configureDesigner({ mode: 'edit' })

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <DevErrorBoundary>
      <App />
    </DevErrorBoundary>
  </React.StrictMode>,
)
