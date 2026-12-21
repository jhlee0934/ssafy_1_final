<script setup>
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { api } from '../api.js'
import AttentionStrip from '../components/stocks/AttentionStrip.vue'
import MarketBriefing from '../components/MarketBriefing.vue'
import SearchBox from '../components/SearchBox.vue'
import logo from '../assets/pago-logo.svg'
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
    <header class="intro">
      <h1 class="brand"><img :src="logo" alt="파고 PAGO" width="196" height="64" /></h1>
      <p class="tagline">{{ HOME_TAGLINE }}</p>
      <div class="actions">
        <SearchBox class="search" label="종목 검색" @select="openStock" />
        <RouterLink to="/signup" class="button">가입하기</RouterLink>
        <RouterLink to="/login" class="button secondary">로그인</RouterLink>
      </div>
    </header>

    <MarketBriefing />

    <div class="split">
      <section class="section" aria-labelledby="features-title">
        <h2 id="features-title">할 수 있는 일</h2>
        <ol class="features">
          <li v-for="(f, n) in HOME_FEATURES" :key="f.title">
            <span class="n">{{ n + 1 }}</span>
            <h3>{{ f.title }}</h3>
            <p>{{ f.text }}</p>
          </li>
        </ol>
      </section>

      <section class="section" aria-labelledby="principles-title">
        <h2 id="principles-title">지키는 원칙</h2>
        <dl class="principles">
          <div v-for="p in HOME_PRINCIPLES" :key="p.title">
            <dt>{{ p.title }}</dt>
            <dd>{{ p.text }}</dd>
          </div>
        </dl>
      </section>
    </div>

    <AttentionStrip v-if="ranking?.results?.length" :ranking="ranking" />
  </section>
</template>

<style scoped>
.intro { padding: var(--space-3) 0 var(--space-2); display: flex; flex-direction: column; gap: var(--space-2); }
.intro h1 { margin: 0; }
.brand img { display: block; height: 3rem; width: auto; }
/* 첫 화면에는 숫자가 없어 한 줄 소개를 굵게 둔다. 크기는 세 단계 안에서(명세서 5.5) */
.tagline { margin: 0; font-size: var(--fs-md); font-weight: 600; text-wrap: pretty; max-width: 40ch; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin-top: var(--space-2); }
.actions .search { flex: 1 1 18rem; max-width: 26rem; }
.features { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--border); }
.features li { display: grid; grid-template-columns: 1.5rem 7rem minmax(0, 1fr); gap: var(--space-1) 0.75rem; align-items: baseline; padding: 0.75rem 0; border-bottom: 1px solid var(--border); }
.features .n { font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); font-variant-numeric: tabular-nums; }
.features h3 { margin: 0; font-size: var(--fs-md); }
.features p { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); text-wrap: pretty; }
@media (max-width: 48rem) { .features li { grid-template-columns: 1.5rem minmax(0, 1fr); } .features p { grid-column: 2; } }
.principles { margin: 0; border-top: 1px solid var(--border); }
.principles div { padding: 0.75rem 0; border-bottom: 1px solid var(--border); }
.principles dt { font-weight: 600; }
.principles dd { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); }
</style>
