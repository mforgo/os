<script lang="ts">
  import { onMount } from 'svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import RadarChart from '../lib/components/RadarChart.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { api, errorMessage } from '../lib/api';
  import type { Card } from '../lib/types';

  type Technique = {
    name: string;
    jp: string;
    group: string;
    kyu: string; // CSJU exam level or 'Reference'
    gokyo?: string;
    type: 'throw' | 'pin' | 'choke' | 'lock';
  };

  type KyuRank = {
    rank: string;
    color: string;
    accent: string;
    note: string;
    exam: boolean;
  };

  type Axis = { key: string; label: string; description: string; value: number };
  type CardStatus = 'unseen' | 'again' | 'hard' | 'good' | 'easy';

  const csjuRanks: KyuRank[] = [
    { rank: '6/5. kyu', color: '#f0d85a', accent: '#a08512', note: 'Bílo-žlutý / žlutý začátek', exam: true },
    { rank: '5. kyu',   color: '#f0d85a', accent: '#a08512', note: 'Žlutý pás', exam: true },
    { rank: '5/4. kyu', color: '#e5a040', accent: '#b06a10', note: 'Žluto-oranžový pás', exam: true },
    { rank: '4. kyu',   color: '#e5a040', accent: '#b06a10', note: 'Oranžový pás', exam: true },
    { rank: '4/3. kyu', color: '#5c8a5e', accent: '#3e6d40', note: 'Oranžovo-zelený pás', exam: true },
    { rank: '3. kyu',   color: '#5c8a5e', accent: '#3e6d40', note: 'Zelený pás', exam: true },
    { rank: '3/2. kyu', color: '#4b78b5', accent: '#2e5a96', note: 'Zeleno-modrý pás', exam: true },
    { rank: '2. kyu',   color: '#4b78b5', accent: '#2e5a96', note: 'Modrý pás', exam: true },
    { rank: '1. kyu',   color: '#6b5b53', accent: '#4a3d37', note: 'Hnědý pás', exam: true },
  ];

  type SyllabusItem = { name: string; group: 'UKEMI' | 'NAGE-WAZA' | 'KATAME-WAZA' | 'HAIRI-KATA' | 'KOMBINACE'; note?: string };
  type SyllabusSection = { rank: string; items: SyllabusItem[] };

  // Exact ČSJu Zkušební řád část I, platný od 1.6.2025 (as provided)
  const csjuSyllabus: SyllabusSection[] = [
    { rank: '6/5. kyu', items: [
      { name: 'ushiro-ukemi', group: 'UKEMI' }, { name: 'yoko-ukemi', group: 'UKEMI' }, { name: 'mae-mawari-ukemi', group: 'UKEMI' },
      { name: 'sasae-tsurikomi-ashi', group: 'NAGE-WAZA' }, { name: 'o-soto-otoshi', group: 'NAGE-WAZA' }, { name: 'tai-otoshi', group: 'NAGE-WAZA' },
      { name: 'přechod do kesa-gatame z kleku', group: 'KATAME-WAZA' }, { name: 'přechod do mune-gatame uke leží na břiše', group: 'KATAME-WAZA' },
    ]},
    { rank: '5. kyu', items: [
      { name: 'ushiro-ukemi', group: 'UKEMI' }, { name: 'yoko-ukemi', group: 'UKEMI' }, { name: 'mae-mawari-ukemi', group: 'UKEMI' },
      { name: 'hiza-guruma', group: 'NAGE-WAZA' }, { name: 'ko-soto-gari', group: 'NAGE-WAZA' }, { name: 'de-ashi-harai', group: 'NAGE-WAZA' }, { name: 'o-goshi', group: 'NAGE-WAZA' },
      { name: 'Kolečko držení: kesa-gatame ➔ kata-gatame ➔ tate-shiho-gatame ➔ mune-gatame ➔ yoko-shiho-gatame ➔ kami-shiho-gatame', group: 'KATAME-WAZA' },
    ]},
    { rank: '5/4. kyu', items: [
      { name: 'ushiro-ukemi', group: 'UKEMI' }, { name: 'yoko-ukemi', group: 'UKEMI' }, { name: 'mae-mawari-ukemi', group: 'UKEMI' },
      { name: 'uki-goshi', group: 'NAGE-WAZA' }, { name: 'harai-goshi', group: 'NAGE-WAZA' }, { name: 'o-uchi-gari', group: 'NAGE-WAZA' }, { name: 'seoi-nage-morote', group: 'NAGE-WAZA' },
      { name: 'kesa-gatame + 2 úniky', group: 'KATAME-WAZA' }, { name: 'kuzure-kesa-gatame + únik', group: 'KATAME-WAZA' }, { name: 'ushiro-kesa-gatame + únik', group: 'KATAME-WAZA' }, { name: 'kata-gatame + únik', group: 'KATAME-WAZA' },
      { name: 'uke v parteru na čtyřech, uke na břiše, uke na zádech, tori na zádech', group: 'HAIRI-KATA' },
      { name: '2 x renzoku-waza  2 x renraku-waza  2 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '4. kyu', items: [
      { name: 'ushiro-ukemi', group: 'UKEMI' }, { name: 'yoko-ukemi', group: 'UKEMI' }, { name: 'mae-mawari-ukemi', group: 'UKEMI' },
      { name: 'okuri-ashi-harai', group: 'NAGE-WAZA' }, { name: 'o-soto-gari', group: 'NAGE-WAZA' }, { name: 'ko-uchi-gari', group: 'NAGE-WAZA' }, { name: 'seoi-nage-ippon', group: 'NAGE-WAZA' },
      { name: 'yoko-shiho-gatame + únik', group: 'KATAME-WAZA' }, { name: 'kami-shiho-gatame + únik', group: 'KATAME-WAZA' }, { name: 'tate-shiho-gatame + únik', group: 'KATAME-WAZA' }, { name: 'ura-gatame + únik', group: 'KATAME-WAZA' },
      { name: 'uke na břiše, uke na zádech, tori v parteru - uke útočí shora, tori na zádech', group: 'HAIRI-KATA' },
      { name: '2 x renzoku-waza  2 x renraku-waza  2 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '4/3. kyu', items: [
      { name: 'tomoe-nage', group: 'NAGE-WAZA' }, { name: 'hane-goshi', group: 'NAGE-WAZA' }, { name: 'goshi-guruma', group: 'NAGE-WAZA' }, { name: 'ushiro-goshi', group: 'NAGE-WAZA' },
      { name: 'nami-juji-jime', group: 'KATAME-WAZA' }, { name: 'gyaku-juji-jime', group: 'KATAME-WAZA' }, { name: 'kata-juji-jime', group: 'KATAME-WAZA' }, { name: 'hadaka-jime', group: 'KATAME-WAZA' },
      { name: '4 různé varianty pokročilejších přechodů do osaekomi-waza', group: 'HAIRI-KATA' },
      { name: '3 x renzoku-waza  3 x renraku-waza  3 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '3. kyu', items: [
      { name: 'uchi-mata', group: 'NAGE-WAZA' }, { name: 'soto-makikomi', group: 'NAGE-WAZA' }, { name: 'tani-otoshi', group: 'NAGE-WAZA' }, { name: 'sode-tsurikomi-goshi', group: 'NAGE-WAZA' },
      { name: 'ude-garami', group: 'KATAME-WAZA' }, { name: 'okuri-eri-jime', group: 'KATAME-WAZA' }, { name: 'ude-hishigi-ude-gatame', group: 'KATAME-WAZA' }, { name: 'ryote-jime', group: 'KATAME-WAZA' }, { name: 'ude-hishigi-juji-gatame', group: 'KATAME-WAZA' }, { name: 'katate-jime', group: 'KATAME-WAZA' },
      { name: '2 varianty přechodu do shime-waza, 2 varianty přechodu do osaekomi-waza', group: 'HAIRI-KATA' },
      { name: '3 x renzoku-waza  3 x renraku-waza  3 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '3/2. kyu', items: [
      { name: 'harai-tsurikomi-ashi', group: 'NAGE-WAZA' }, { name: 'ashi-guruma', group: 'NAGE-WAZA' }, { name: 'sumi-gaeshi', group: 'NAGE-WAZA' }, { name: 'yoko-otoshi', group: 'NAGE-WAZA' },
      { name: 'ude-hishigi-ashi-gatame', group: 'KATAME-WAZA' }, { name: 'sankaku-jime  sode-guruma-jime', group: 'KATAME-WAZA' }, { name: 'ude-hishigi-hiza-gatame  ude-hishigi-te-gatame', group: 'KATAME-WAZA' }, { name: 'tsukkomi-jime', group: 'KATAME-WAZA' },
      { name: '2 varianty přechodu do osaekomi-waza, 2 varianty přechodu do shime-waza, 2 varianty přechodu do kansetsu-waza', group: 'HAIRI-KATA' },
      { name: '4 x renzoku-waza  4 x renraku-waza  4 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '2. kyu', items: [
      { name: 'ko-soto-gake', group: 'NAGE-WAZA' }, { name: 'sumi-otoshi', group: 'NAGE-WAZA' }, { name: 'o-soto-guruma', group: 'NAGE-WAZA' }, { name: 'yoko-wakare', group: 'NAGE-WAZA' }, { name: 'morote-gari', group: 'NAGE-WAZA' },
      { name: 'nage-no-kata: 1.série te-waza: uki-otoshi, seoi-nage, kata-guruma', group: 'NAGE-WAZA' },
      { name: 'nage-no-kata: 2.série goshi-waza: uki-goshi, harai-goshi, tsurikomi-goshi', group: 'NAGE-WAZA' },
      { name: 'ude-hishigi-sankaku-gatame', group: 'KATAME-WAZA' }, { name: 'ude-hishigi-waki-gatame', group: 'KATAME-WAZA' }, { name: 'ude-hishigi-hara-gatame', group: 'KATAME-WAZA' },
      { name: '2 varianty přechodu do osaekomi-waza, 2 varianty přechodu do shime-waza, 2 varianty přechodu do kansetsu-waza', group: 'HAIRI-KATA' },
      { name: '4 x renzoku-waza  4 x renraku-waza  4 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
    { rank: '1. kyu', items: [
      { name: 'tsuri-goshi', group: 'NAGE-WAZA' }, { name: 'utsuri-goshi', group: 'NAGE-WAZA' }, { name: 'sukui-nage', group: 'NAGE-WAZA' }, { name: 'o-guruma', group: 'NAGE-WAZA' }, { name: 'hane-makikomi', group: 'NAGE-WAZA' },
      { name: 'nage-no-kata: 3.série ashi-waza: okuri-ashi-harai, sasae-tsurikomi-ashi, uchi-mata', group: 'NAGE-WAZA' },
      { name: 'nage-no-kata: 4.série masutemi-waza: tomoe-nage, ura-nage, sumi-gaeshi', group: 'NAGE-WAZA' },
      { name: 'nage-no-kata: 5.série yoko-sutemi-waza: yoko-gake, yoko-guruma, uki-waza', group: 'NAGE-WAZA' },
      { name: '2 varianty přechodu do osaekomi-waza, 2 varianty přechodu do shime-waza, 2 varianty přechodu do kansetsu-waza', group: 'HAIRI-KATA' },
      { name: '5 x renzoku-waza  5 x renraku-waza  5 x gaeshi-waza', group: 'KOMBINACE' },
    ]},
  ];


  // Full Kodokan nage-waza reference (all 67) + katame-waza
  const allReference: Technique[] = [
    // Gokyo
    { name:'De-ashi-harai', jp:'出足払', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'Hiza-guruma', jp:'膝車', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'Sasae-tsurikomi-ashi', jp:'支釣込足', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'Uki-goshi', jp:'浮腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'O-soto-gari', jp:'大外刈', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'O-goshi', jp:'大腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'O-uchi-gari', jp:'大内刈', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'Seoi-nage', jp:'背負投', group:'Te-waza', kyu:'Reference', gokyo:'Dai Ikkyo', type:'throw' },
    { name:'Ko-soto-gari', jp:'小外刈', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Ko-uchi-gari', jp:'小内刈', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Koshi-guruma', jp:'腰車', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Tsurikomi-goshi', jp:'釣込腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Okuri-ashi-harai', jp:'送足払', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Tai-otoshi', jp:'体落', group:'Te-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Harai-goshi', jp:'払腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Uchi-mata', jp:'内股', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Nikyo', type:'throw' },
    { name:'Ko-soto-gake', jp:'小外掛', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Tsuri-goshi', jp:'釣腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Yoko-otoshi', jp:'横落', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Ashi-guruma', jp:'足車', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Hane-goshi', jp:'跳腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Harai-tsurikomi-ashi', jp:'払釣込足', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Tomoe-nage', jp:'巴投', group:'Ma-sutemi-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Kata-guruma', jp:'肩車', group:'Te-waza', kyu:'Reference', gokyo:'Dai Sankyo', type:'throw' },
    { name:'Sumi-gaeshi', jp:'隅返', group:'Ma-sutemi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Tani-otoshi', jp:'谷落', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Hane-makikomi', jp:'跳巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Sukui-nage', jp:'掬投', group:'Te-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Utsuri-goshi', jp:'移腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'O-guruma', jp:'大車', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Soto-makikomi', jp:'外巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'Uki-otoshi', jp:'浮落', group:'Te-waza', kyu:'Reference', gokyo:'Dai Yonkyo', type:'throw' },
    { name:'O-soto-guruma', jp:'大外車', group:'Ashi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Uki-waza', jp:'浮技', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Yoko-wakare', jp:'横分', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Yoko-guruma', jp:'横車', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Ushiro-goshi', jp:'後腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Ura-nage', jp:'裏投', group:'Ma-sutemi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Sumi-otoshi', jp:'隅落', group:'Te-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    { name:'Yoko-gake', jp:'横掛', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Dai Gokyo', type:'throw' },
    // Habukareta
    { name:'Obi-otoshi', jp:'帯落', group:'Te-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Seoi-otoshi', jp:'背負落', group:'Te-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Yama-arashi', jp:'山嵐', group:'Te-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'O-soto-otoshi', jp:'大外落', group:'Ashi-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Daki-wakare', jp:'抱分', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Hikikomi-gaeshi', jp:'引込返', group:'Ma-sutemi-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Tawara-gaeshi', jp:'俵返', group:'Ma-sutemi-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    { name:'Uchi-makikomi', jp:'内巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Habukareta', type:'throw' },
    // Shinmeisho
    { name:'Morote-gari', jp:'双手刈', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Kuchiki-taoshi', jp:'朽木倒', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Kibisu-gaeshi', jp:'踵返', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Uchi-mata-sukashi', jp:'内股透', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Tsubame-gaeshi', jp:'燕返', group:'Ashi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Kouchi-gaeshi', jp:'小内返', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Ouchi-gaeshi', jp:'大内返', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Hane-goshi-gaeshi', jp:'跳腰返', group:'Ashi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Harai-goshi-gaeshi', jp:'払腰返', group:'Ashi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Uchi-mata-gaeshi', jp:'内股返', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Ippon-seoi-nage', jp:'一本背負投', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Sode-tsurikomi-goshi', jp:'袖釣込腰', group:'Koshi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Obi-tori-gaeshi', jp:'帯取返', group:'Te-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Kouchi-makikomi', jp:'小内巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Uchi-mata-makikomi', jp:'内股巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Kani-basami', jp:'蟹挟', group:'Ashi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'O-soto-makikomi', jp:'大外巻込', group:'Yoko-sutemi-waza', kyu:'Reference', gokyo:'Shinmeisho', type:'throw' },
    { name:'Uki-gatame', jp:'浮固', group:'Osaekomi-waza', kyu:'Reference', gokyo:'Katame-waza', type:'pin' },
    { name:'Ura-gatame', jp:'裹固', group:'Osaekomi-waza', kyu:'Reference', gokyo:'Katame-waza', type:'pin' },
    { name:'Ushiro-kesa-gatame', jp:'後袈裟固', group:'Osaekomi-waza', kyu:'Reference', gokyo:'Katame-waza', type:'pin' },
    { name:'Kuzure-kami-shiho-gatame', jp:'崩上四方固', group:'Osaekomi-waza', kyu:'Reference', gokyo:'Katame-waza', type:'pin' },
    { name:'Kata-te-jime', jp:'片手絞', group:'Shime-waza', kyu:'Reference', gokyo:'Katame-waza', type:'choke' },
    { name:'Ryote-jime', jp:'両手絞', group:'Shime-waza', kyu:'Reference', gokyo:'Katame-waza', type:'choke' },
    { name:'Tsukkomi-jime', jp:'突込絞', group:'Shime-waza', kyu:'Reference', gokyo:'Katame-waza', type:'choke' },
    { name:'Ude-hishigi-ashi-gatame', jp:'腕挫脚固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ude-hishigi-hara-gatame', jp:'腕挫腹固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ude-hishigi-hiza-gatame', jp:'腕挫膝固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ude-hishigi-sankaku-gatame', jp:'腕挫三角固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ude-hishigi-te-gatame', jp:'腕挫手固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ude-hishigi-waki-gatame', jp: '腕挫腋固', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
    { name:'Ashi-garami', jp:'足緘', group:'Kansetsu-waza', kyu:'Reference', gokyo:'Katame-waza', type:'lock' },
  ];

  function norm(s: string): string { return s.toLowerCase().replace(/[^a-z0-9]+/g, ''); }
  function cardStatus(card: Card | undefined): CardStatus {
    if (!card) return 'unseen';
    const reps = card.reps ?? 0; const rating = card.last_rating ?? null;
    if (reps <= 0 || rating === null) return 'unseen';
    if (rating === 1) return 'again'; if (rating === 2) return 'hard'; if (rating === 4) return 'easy'; return 'good';
  }
  function statusScore(status: CardStatus): number { return status === 'easy' ? 5 : status === 'good' ? 4 : status === 'hard' ? 2.5 : status === 'again' ? 1 : 0; }
  function statusLabel(status: CardStatus): string { return status === 'unseen' ? 'Not seen' : status.charAt(0).toUpperCase() + status.slice(1); }
  function statusBadge(status: CardStatus): string { return (status === 'good' || status === 'easy') ? 'badge-sage' : status === 'hard' ? 'badge-amber' : status === 'again' ? 'badge-rose' : ''; }
  function typeBadge(type: Technique['type']): string { return type === 'throw' ? 'badge-accent' : type === 'pin' ? 'badge-sage' : type === 'choke' ? 'badge-amber' : 'badge-rose'; }
  // The syllabus label ("6/5. kyu") is not the stored tag ("csju-6-5").
  function rankTag(rank: string): string {
    return `csju-${rank.replace(/\.\s*kyu$/i, '').replace(/\./g, '').trim().replace(/\//g, '-')}`;
  }

  let allCards = $state<Card[]>([]);
  let loading = $state(true);
  let loadError = $state('');
  let activeKyu = $state<string>('all');
  let search = $state('');
  let viewMode = $state<'csju' | 'all'>('csju');

  async function load() {
    loading = true; loadError = '';
    try { allCards = await api.listAllCards(); }
    catch (e) { loadError = errorMessage(e); }
    finally { loading = false; }
  }
  onMount(load);

  const judoCards = $derived(allCards.filter((c) => /\bjudo\b/i.test(c.tags || '') || c.deck_name === 'Judo'));
  const mathCards = $derived(allCards.filter((c) => {
    const t = (c.tags || '').toLowerCase();
    return /(matematika|math|analy|lingebra|algebra|calculus|discrete|proof|kombinator|pravdepodobnost|teorie|logika|posloupnost|limita|derivace|matice|vektor)/.test(t)
      || ['Analýza', 'Lineární algebra', 'Disktrétní matematika'].includes(c.deck_name || '');
  }));

  function findCardForTechnique(t: Technique): Card | undefined {
    const tn = norm(t.name);
    const candidates = judoCards.filter((c) => {
      const s = norm(c.sfld || ''); const f = norm((c.flds || '').split('\x1f')[0] || '');
      return s === tn || f === tn || s.includes(tn) || tn.includes(s);
    });
    if (!candidates.length) return undefined;
    return candidates.sort((a, b) => (b.reps ?? 0) - (a.reps ?? 0) || (b.last_review ?? 0) - (a.last_review ?? 0))[0];
  }

  const techniqueStatus = $derived.by(() => {
    const map = new Map<string, CardStatus>();
    for (const sec of csjuSyllabus) for (const it of sec.items) {
      const parts = it.name.split(/[:➔,]/).map(x=>x.trim()).filter(x=>/[a-zA-Z]/.test(x) && !/^nage-no-kata$/i.test(x) && !/^\d+\./.test(x) && !/serie/i.test(x) && !/waza$/i.test(x));
      const names = parts.length ? parts : [it.name];
      let best: CardStatus = 'unseen';
      for (const nm of names) {
        const card = findCardForTechnique({name:nm} as Technique);
        const st = cardStatus(card);
        const rank = ['unseen','again','hard','good','easy'].indexOf(st);
        if (rank > ['unseen','again','hard','good','easy'].indexOf(best)) best = st;
      }
      // try whole item
      const whole = cardStatus(findCardForTechnique({name:it.name} as Technique));
      if (['unseen','again','hard','good','easy'].indexOf(whole) > ['unseen','again','hard','good','easy'].indexOf(best)) best = whole;
      map.set(sec.rank+'|'+it.group+'|'+it.name, best);
    }
    return map;
  });

  const filteredReference = $derived.by(() => {
    const q = search.trim().toLowerCase();
    return allReference.filter((t) =>
      !q || [t.name, t.jp, t.group, t.gokyo ?? '', t.type].some((v) => v.toLowerCase().includes(q)),
    );
  });

  const filteredSyllabus = $derived.by(() => {
    const q = search.trim().toLowerCase();
    return csjuSyllabus.filter(sec => activeKyu==='all' || sec.rank===activeKyu).map(sec => {
      const items = sec.items.filter(it => !q || it.name.toLowerCase().includes(q) || it.group.toLowerCase().includes(q) || sec.rank.toLowerCase().includes(q));
      return { ...sec, items };
    }).filter(sec => sec.items.length>0);
  });

  function avgScore(items: { status: CardStatus }[]): number {
    if (!items.length) return 0;
    const seen = items.filter((i) => i.status !== 'unseen');
    if (!seen.length) return 0.5;
    const perf = seen.reduce((s, i) => s + statusScore(i.status), 0) / seen.length;
    const coverage = seen.length / items.length;
    return Math.max(0, Math.min(5, perf * 0.7 + coverage * 5 * 0.3));
  }

  const allSyllabusStatuses = $derived(filteredSyllabus.flatMap(s => s.items.map(it => ({status: techniqueStatus.get(s.rank+'|'+it.group+'|'+it.name) ?? 'unseen', group: it.group, name: it.name}))));
  const judoAxes = $derived.by<Axis[]>(() => {
    const by = (pred: (t:any)=>boolean) => allSyllabusStatuses.filter(pred);
    return [
      { key:'nage', label:'Nage-waza', description:'Throws in syllabus', value:+avgScore(by(t=>t.group==='NAGE-WAZA')).toFixed(1) },
      { key:'katame', label:'Katame-waza', description:'Pins/chokes/locks', value:+avgScore(by(t=>t.group==='KATAME-WAZA')).toFixed(1) },
      { key:'ukemi', label:'Ukemi', description:'Breakfalls', value:+avgScore(by(t=>t.group==='UKEMI')).toFixed(1) },
      { key:'hairi', label:'Hairi-kata', description:'Transitions', value:+avgScore(by(t=>t.group==='HAIRI-KATA')).toFixed(1) },
      { key:'kombi', label:'Kombinace', description:'Renzoku/renraku/gaeshi', value:+avgScore(by(t=>t.group==='KOMBINACE')).toFixed(1) },
      { key:'recall', label:'Recall', description:'Overall syllabus recall', value:+avgScore(allSyllabusStatuses).toFixed(1) },
    ];
  });

  function mathAxisScore(pred: (c: Card) => boolean): number {
    const items = mathCards.filter(pred); if (!items.length) return 0.5;
    const seen = items.filter((c) => (c.reps ?? 0) > 0 && c.last_rating != null);
    if (!seen.length) return 0.5;
    const perf = seen.reduce((s, c) => s + statusScore(cardStatus(c)), 0) / seen.length;
    return Math.max(0, Math.min(5, +(perf * 0.7 + (seen.length / items.length) * 5 * 0.3).toFixed(1)));
  }
  const mathAxes = $derived.by<Axis[]>(() => {
    const has = (c: Card, ...keys: string[]) => { const t = `${c.tags||''} ${c.deck_name||''} ${c.sfld||''}`.toLowerCase(); return keys.some((k) => t.includes(k)); };
    return [
      { key:'algebra', label:'Algebra', description:'Algebra/equations', value: mathAxisScore((c) => has(c,'algebra','lingebra','matice','rovnic','vektor','těles')) },
      { key:'calculus', label:'Calculus', description:'Limits, derivatives, analysis', value: mathAxisScore((c) => has(c,'analýza','analy','limita','derivace','integr','posloupnost','calculus')) },
      { key:'proof', label:'Proofs', description:'Proof/logic/theory', value: mathAxisScore((c) => has(c,'důkaz','proof','logika','teorie','věta')) },
      { key:'discrete', label:'Discrete', description:'Combinatorics/probability/discrete', value: mathAxisScore((c) => has(c,'diskr','kombinator','pravdepodobnost','graf','discrete','combi')) },
      { key:'linear', label:'Linear alg.', description:'Linear algebra/vector spaces', value: mathAxisScore((c) => has(c,'lingebra','lineární','matice','vektor','prostor','linear')) },
      { key:'problem', label:'Problem solving', description:'Overall math recall', value: mathAxisScore(() => true) },
    ];
  });

  const judoWeaknesses = $derived([...judoAxes].sort((a,b)=>a.value-b.value).slice(0,2));
  const mathWeaknesses = $derived([...mathAxes].sort((a,b)=>a.value-b.value).slice(0,2));
  const judoAverage = $derived((judoAxes.reduce((s,a)=>s+a.value,0)/judoAxes.length).toFixed(1));
  const mathAverage = $derived((mathAxes.reduce((s,a)=>s+a.value,0)/mathAxes.length).toFixed(1));
  const seenJudo = $derived(allSyllabusStatuses.filter((t)=>t.status!=='unseen').length);
  const goodJudo = $derived(allSyllabusStatuses.filter((t)=>t.status==='good'||t.status==='easy').length);
  const weakJudo = $derived(allSyllabusStatuses.filter((t)=>t.status==='again'||t.status==='hard').length);
</script>

<PageHeader
  eyebrow="Training reference"
  title="Judo & Math."
  lede="All Kodokan techniques as review cards. ČSJu exam kyu (6/5–1) shown as the main path; diamond charts are computed from card performance (unseen/again pull down, good/easy push up)."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    {loading ? 'Loading…' : 'Refresh'}
  </button>
  <a class="btn btn-primary" href="#/review">
    <Icon name="play" size={15} />
    Review cards
  </a>
</PageHeader>

{#if loadError}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem"><Icon name="alert" size={17} /><span>{loadError}</span></div>
{/if}

<div class="grid grid-4" style="margin-bottom:1rem">
  <StatCard label="Syllabus items" value={allSyllabusStatuses.length} detail={`${seenJudo} linked/seen`} icon="book" tone="ink" />
  <StatCard label="Strong / Weak" value={`${goodJudo} / ${weakJudo}`} detail="Good+easy vs again+hard" icon="award" tone="amber" />
  <StatCard label="Judo avg" value={judoAverage} detail={`Weakest: ${judoWeaknesses.map((a)=>a.label).join(', ')}`} icon="chart" tone="accent" />
  <StatCard label="Math avg" value={mathAverage} detail={`Weakest: ${mathWeaknesses.map((a)=>a.label).join(', ')}`} icon="calculator" tone="sage" />
</div>

<div class="diamond-grid">
  <section class="panel">
    <div class="panel-header">
      <div><div class="eyebrow">Judo profile</div><h2 style="margin-top:.3rem">Diamond: Judo</h2><p class="muted" style="margin-top:.35rem;font-size:.78rem">Computed from linked review cards (last rating + coverage). Not seen = weakness.</p></div>
      <span class="badge">{seenJudo}/{allSyllabusStatuses.length} seen</span>
    </div>
    <div class="panel-body chart-body">
      <RadarChart axes={judoAxes} color="rgb(var(--accent))" fill="rgb(var(--accent) / 0.16)" />
      <div class="weakness-callout"><span class="eyebrow">Weakness focus</span><p>{#each judoWeaknesses as axis, i}<strong>{axis.label}</strong> ({axis.value}/5){i < judoWeaknesses.length - 1 ? ' · ' : ''}{/each}</p></div>
      <div class="axis-list">{#each judoAxes as axis}<div class="axis-row"><div class="axis-head"><span>{axis.label}</span><span class="mono muted">{axis.value}/5</span></div><div class="bar-track"><div class="bar-fill accent" style={`width:${(axis.value/5)*100}%`}></div></div><span class="axis-desc">{axis.description}</span></div>{/each}</div>
    </div>
  </section>
  <section class="panel">
    <div class="panel-header">
      <div><div class="eyebrow">Math profile</div><h2 style="margin-top:.3rem">Diamond: Math</h2><p class="muted" style="margin-top:.35rem;font-size:.78rem">Computed from math-tagged review cards across decks. Missing reviews count as weakness.</p></div>
      <span class="badge">{mathCards.filter((c)=>(c.reps??0)>0).length}/{mathCards.length} seen</span>
    </div>
    <div class="panel-body chart-body">
      <RadarChart axes={mathAxes} color="rgb(var(--sage))" fill="rgb(var(--sage) / 0.16)" />
      <div class="weakness-callout"><span class="eyebrow">Weakness focus</span><p>{#each mathWeaknesses as axis, i}<strong>{axis.label}</strong> ({axis.value}/5){i < mathWeaknesses.length - 1 ? ' · ' : ''}{/each}</p></div>
      <div class="axis-list">{#each mathAxes as axis}<div class="axis-row"><div class="axis-head"><span>{axis.label}</span><span class="mono muted">{axis.value}/5</span></div><div class="bar-track"><div class="bar-fill sage" style={`width:${(axis.value/5)*100}%`}></div></div><span class="axis-desc">{axis.description}</span></div>{/each}</div>
    </div>
  </section>
</div>

<section class="panel" style="margin-top:1rem">
  <div class="panel-header">
    <div>
      <div class="eyebrow">ČSJu zkušební řád</div>
      <h2 style="margin-top:.3rem">Kyu 6/5 – 1</h2>
      <p class="muted" style="margin-top:.35rem;font-size:.78rem">Zkušební řád Juda ČSJu – část I, platný od 1.6.2025. Zobrazeno přesně podle zadaného obsahu. Syllabus rows are exam requirements, not one review card each — only linked technique cards can be queued.</p>
    </div>
    <div class="row" style="gap:.5rem; align-items:center; flex-wrap:wrap; justify-content:flex-end">
      <div class="view-toggle" role="group" aria-label="Technique list view">
        <button type="button" class:active={viewMode === 'csju'} onclick={() => viewMode = 'csju'}>Syllabus</button>
        <button type="button" class:active={viewMode === 'all'} onclick={() => viewMode = 'all'}>All reference</button>
      </div>
      {#if viewMode === 'csju' && activeKyu !== 'all'}
        <a class="btn btn-sm btn-primary" href={`#/review?tags=${encodeURIComponent(rankTag(activeKyu))}`}>
          Review {activeKyu}
        </a>
      {/if}
      <span class="badge">{viewMode === 'all' ? `${allReference.length} techniques` : `${allSyllabusStatuses.length} items`}</span>
    </div>
  </div>
  <div class="panel-body">
    <div class="filter-bar">
      <label class="field search-field"><span class="label">Search</span><input class="input" type="search" placeholder={viewMode === 'all' ? 'Technique, group, gokyo, type...' : 'Technique, group, kyu...'} bind:value={search} /></label>
      {#if viewMode === 'csju'}
        <div class="kyu-filters" role="group" aria-label="Filter by kyu">
          <button class="filter-chip" class:active={activeKyu === 'all'} type="button" onclick={() => activeKyu = 'all'}>All</button>
          {#each csjuRanks as rank}
            <button class="filter-chip" class:active={activeKyu === rank.rank} type="button" style={`--chip:${rank.accent}`} onclick={() => activeKyu = activeKyu === rank.rank ? 'all' : rank.rank}>{rank.rank}</button>
          {/each}
        </div>
      {:else}
        <span class="hint">Full Kodokan reference — throws, pins, chokes and joint locks. Grouped by gokyo where listed.</span>
      {/if}
    </div>

    {#if viewMode === 'all'}
      <div class="tech-table-wrap">
        <table class="tech-table">
          <thead><tr><th>Technique</th><th>Kanji</th><th>Group</th><th>Gokyo</th><th>Type</th></tr></thead>
          <tbody>
            {#each filteredReference as t (t.name + t.group)}
              <tr>
                <td><strong style="font-size:.8rem">{t.name}</strong></td>
                <td class="jp">{t.jp}</td>
                <td><span class="badge">{t.group}</span></td>
                <td class="muted">{t.gokyo ?? '—'}</td>
                <td><span class={`badge ${typeBadge(t.type)}`}>{t.type}</span></td>
              </tr>
            {:else}
              <tr><td colspan="5" class="muted" style="padding:1rem">No reference techniques match the current filter.</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {:else}
    <div class="kyu-list">
      {#each filteredSyllabus as sec (sec.rank)}
        {@const rank = csjuRanks.find(r=>r.rank===sec.rank)}
        <details class="kyu-group" open>
          <summary class="kyu-summary">
            <span class="kyu-dot" style={`background:${rank?.accent ?? '#666'}`}></span>
            <span class="kyu-title"><strong>{sec.rank}</strong><span class="muted">{rank?.note ?? ''}</span></span>
            <span class="badge">{sec.items.filter(i => (techniqueStatus.get(sec.rank+'|'+i.group+'|'+i.name) ?? 'unseen') !== 'unseen').length}/{sec.items.length} seen</span>
          </summary>
          <div class="tech-table-wrap">
            <table class="tech-table">
              <thead><tr><th>Skupina</th><th>Požadavek</th><th>Review status</th></tr></thead>
              <tbody>
                {#each sec.items as it (sec.rank+it.group+it.name)}
                  {@const st = techniqueStatus.get(sec.rank+'|'+it.group+'|'+it.name) ?? 'unseen'}
                  <tr>
                    <td><span class="badge">{it.group}</span></td>
                    <td><strong style="font-size:.8rem">{it.name}</strong></td>
                    <td><span class={`badge ${statusBadge(st)}`}>{statusLabel(st)}</span></td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
        </details>
      {:else}
        <p class="muted" style="padding:1rem 0">No syllabus items match the current filter.</p>
      {/each}
    </div>
    {/if}
  </div>
</section>

<style>
  .diamond-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1rem; }
  .chart-body { display:flex; flex-direction:column; gap:1rem; }
  .weakness-callout { padding:.75rem .9rem; border:1px solid rgb(var(--line)/.75); border-radius:.65rem; background:rgb(var(--paper)/.45); }
  .weakness-callout p { margin-top:.3rem; font-size:.82rem; }
  .axis-list { display:grid; gap:.7rem; }
  .axis-row { display:grid; gap:.2rem; }
  .axis-head { display:flex; justify-content:space-between; gap:.75rem; font-size:.76rem; font-weight:550; }
  .axis-desc { color:rgb(var(--muted)); font-size:.68rem; line-height:1.35; }
  .bar-track { height:.45rem; border-radius:999px; background:rgb(var(--line)/.45); overflow:hidden; }
  .bar-fill { height:100%; border-radius:inherit; }
  .bar-fill.accent { background:rgb(var(--accent)); }
  .bar-fill.sage { background:rgb(var(--sage)); }
  .filter-bar { display:flex; flex-direction:column; gap:.85rem; margin-bottom:1rem; }
  .search-field { max-width:28rem; }
  .kyu-filters { display:flex; flex-wrap:wrap; gap:.45rem; }
  .filter-chip { padding:.35rem .7rem; border:1px solid rgb(var(--line)); border-radius:999px; background:rgb(var(--surface)); color:rgb(var(--muted)); font-size:.72rem; font-family:'IBM Plex Mono',monospace; transition:border-color 140ms,color 140ms,background 140ms; }
  .filter-chip:hover { color:rgb(var(--ink)); border-color:rgb(var(--muted)/.35); }
  .filter-chip.active { color:var(--chip,rgb(var(--accent))); border-color:color-mix(in srgb,var(--chip,rgb(var(--accent))) 45%,transparent); background:color-mix(in srgb,var(--chip,rgb(var(--accent))) 10%,transparent); }
  .kyu-list { display:flex; flex-direction:column; gap:.65rem; }
  .kyu-group { border:1px solid rgb(var(--line)/.75); border-radius:.75rem; background:rgb(var(--surface)/.55); overflow:hidden; }
  .kyu-summary { display:flex; align-items:center; gap:.75rem; padding:.85rem 1rem; cursor:pointer; list-style:none; }
  .kyu-summary::-webkit-details-marker { display:none; }
  .kyu-dot { width:.7rem; height:.7rem; border-radius:50%; flex:0 0 auto; }
  .kyu-title { display:flex; flex:1; flex-direction:column; gap:.1rem; min-width:0; }
  .kyu-title strong { font-size:.88rem; }
  .kyu-title .muted { font-size:.72rem; }
  .tech-table-wrap { overflow-x:auto; border-top:1px solid rgb(var(--line)/.6); }
  .tech-table { width:100%; border-collapse:collapse; font-size:.78rem; }
  .tech-table th { padding:.55rem 1rem; text-align:left; color:rgb(var(--muted)); font-family:'IBM Plex Mono',monospace; font-size:.66rem; font-weight:500; letter-spacing:.06em; text-transform:uppercase; background:rgb(var(--paper)/.45); }
  .tech-table td { padding:.55rem 1rem; border-top:1px solid rgb(var(--line)/.45); vertical-align:middle; }
  .jp { color:rgb(var(--muted)); font-size:.92em; }
  .view-toggle { display:flex; border:1px solid rgb(var(--line)); border-radius:.5rem; overflow:hidden; }
  .view-toggle button { padding:.35rem .65rem; font-size:.72rem; background:transparent; color:rgb(var(--muted)); border:0; cursor:pointer; }
  .view-toggle button.active { background:rgb(var(--accent)/.12); color:rgb(var(--accent)); font-weight:550; }
  @media (max-width:980px) { .diamond-grid { grid-template-columns:1fr; } }
</style>
