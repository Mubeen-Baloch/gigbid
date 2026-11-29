# 3. The shipped RAG pipeline is chosen by measurement
Status: accepted

Pre-registered hypothesis H1: "requirement decomposition + hybrid + rerank + outcome boost" beats V0
on nDCG@10. `rag.variant: auto` ships whichever pipeline has the best nDCG@10 in
`evals/results/rag_variants.json`, so a config default can never silently override the evidence.
Result on the offline backends: H1 was beaten by V8 (decomposition + hybrid + rerank + corrective);
the ablation shows outcome boosting and the lexical reranker each lower nDCG@10. Re-run with BGE-M3 and
bge-reranker-v2-m3 (`GIGBID_EMBED_BACKEND=sentence-transformers GIGBID_RERANK_BACKEND=cross-encoder`)
before final conclusions: the lexical reranker is a stand-in for a cross-encoder.
