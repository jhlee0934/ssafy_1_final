import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
// 글꼴은 글자 범위별 woff2를 필요한 것만 받는다. 외부 CDN이 아니라 패키지 파일을 같은 출처에서 내보낸다(명세서 5.5)
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'
import './styles.css'
import { vSlide } from './slide.js'

createApp(App).use(createPinia()).use(router).directive('slide', vSlide).mount('#app')
