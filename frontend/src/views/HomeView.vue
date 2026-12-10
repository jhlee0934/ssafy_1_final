<script setup>
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { api } from '../api.js'
import AttentionStrip from '../components/stocks/AttentionStrip.vue'
import SearchBox from '../components/SearchBox.vue'
import { HOME_FEATURES, HOME_PRINCIPLES, HOME_TAGLINE } from '../copy.js'

// 명세서 5.2 첫 화면: 로그인 전에만 보인다(로그인하면 라우터가 /portfolio로 보낸다)
const router = useRouter()
const openStock = (item) => router.push(`/stocks/${item.market}/${item.symbol}`)

// 검색 서버가 꺼지면(503) 랭킹 칸만 숨기고 나머지 소개는 그대로 둔다
const ranking = ref(null)
api('/ranking/attention').then((r) => { ranking.value = r }, () => {})
</script>

<template>
  <section class="page home">
    <header class="hero">
      <h1>포트폴리오 위험 점검</h1>
      <p class="tagline">{{ HOME_TAGLINE }}</p>
      <div class="actions">
        <SearchBox class="search" label="종목 검색" @select="openStock" />
        <RouterLink to="/signup" class="button">가입하기</RouterLink>
        <RouterLink to="/login" class="button secondary">로그인</RouterLink>
      </div>
    </header>

    <section aria-labelledby="features-title">
      <h2 id="features-title" class="sr-only">할 수 있는 일</h2>
      <ol class="features">
        <li v-for="(f, n) in HOME_FEATURES" :key="f.title" class="card">
          <span class="n" aria-hidden="true">{{ n + 1 }}</span>
          <h3>{{ f.title }}</h3>
          <p>{{ f.text }}</p>
        </li>
      </ol>
    </section>

    <AttentionStrip v-if="ranking?.results?.length" :ranking="ranking" />

    <section class="card" aria-labelledby="principles-title">
      <h2 id="principles-title">지키는 원칙</h2>
      <dl class="principles">
        <div v-for="p in HOME_PRINCIPLES" :key="p.title">
          <dt>{{ p.title }}</dt>
          <dd>{{ p.text }}</dd>
        </div>
      </dl>
    </section>
  </section>
</template>

<style scoped>
.hero { padding: var(--space-4) 0 var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); }
.hero h1 { margin: 0; font-size: 2rem; letter-spacing: -0.02em; text-wrap: balance; }
.tagline { margin: 0; font-size: 1.15rem; color: var(--text-muted); text-wrap: pretty; word-break: keep-all; max-width: 40ch; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin-top: var(--space-2); }
.actions .search { flex: 1 1 18rem; max-width: 26rem; }
.actions .button { text-decoration: none; }
.features { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: var(--space-3); }
.features li { display: flex; flex-direction: column; gap: var(--space-1); }
.features .n { font-size: var(--fs-xs); font-weight: 700; color: var(--accent); font-variant-numeric: tabular-nums; }
.features h3 { margin: 0; font-size: var(--fs-card); }
.features p { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); line-height: 1.5; text-wrap: pretty; word-break: keep-all; }
.principles { margin: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr)); gap: var(--space-3); }
.principles dt { font-weight: 600; font-size: var(--fs-md); }
.principles dd { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); line-height: 1.5; }
</style>
