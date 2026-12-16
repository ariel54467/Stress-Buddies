| setup                      | model                                                       |   params_m | mode   |   recall@1 |   recall@3 |   recall@5 |   mrr@10 |   recall@1_en |   recall@1_zh |   recall@1_mixed |   mrr@10_en |   mrr@10_zh |   mrr@10_mixed |
|:---------------------------|:------------------------------------------------------------|-----------:|:-------|-----------:|-----------:|-----------:|---------:|--------------:|--------------:|-----------------:|------------:|------------:|---------------:|
| BM25 (keywords)            | -                                                           |          0 | bm25   |      0.611 |      0.81  |      0.841 |    0.709 |         0.667 |         0.5   |            0.667 |       0.784 |       0.56  |          0.785 |
| hashing dense              | hashed keywords (no model)                                  |          0 | dense  |      0.54  |      0.746 |      0.81  |    0.658 |         0.571 |         0.452 |            0.595 |       0.704 |       0.527 |          0.744 |
| hashing + BM25 (hybrid)    | hashed keywords (no model)                                  |          0 | hybrid |      0.571 |      0.778 |      0.841 |    0.691 |         0.619 |         0.476 |            0.619 |       0.758 |       0.548 |          0.767 |
| minilm dense               | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 |        118 | dense  |      0.627 |      0.778 |      0.849 |    0.72  |         0.738 |         0.452 |            0.69  |       0.804 |       0.583 |          0.772 |
| minilm + BM25 (hybrid)     | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 |        118 | hybrid |      0.667 |      0.81  |      0.889 |    0.755 |         0.738 |         0.524 |            0.738 |       0.816 |       0.622 |          0.826 |
| e5-small dense             | intfloat/multilingual-e5-small                              |        118 | dense  |      0.714 |      0.81  |      0.849 |    0.772 |         0.857 |         0.548 |            0.738 |       0.91  |       0.582 |          0.824 |
| e5-small + BM25 (hybrid)   | intfloat/multilingual-e5-small                              |        118 | hybrid |      0.69  |      0.833 |      0.849 |    0.763 |         0.81  |         0.524 |            0.738 |       0.872 |       0.583 |          0.835 |
| e5-base dense              | intfloat/multilingual-e5-base                               |        278 | dense  |      0.746 |      0.833 |      0.849 |    0.794 |         0.833 |         0.571 |            0.833 |       0.889 |       0.612 |          0.88  |
| e5-base + BM25 (hybrid)    | intfloat/multilingual-e5-base                               |        278 | hybrid |      0.69  |      0.825 |      0.857 |    0.763 |         0.81  |         0.5   |            0.762 |       0.873 |       0.566 |          0.85  |
| bge-m3 dense               | BAAI/bge-m3                                                 |        568 | dense  |      0.849 |      0.944 |      0.984 |    0.907 |         0.929 |         0.762 |            0.857 |       0.949 |       0.856 |          0.915 |
| bge-m3 + BM25 (hybrid)     | BAAI/bge-m3                                                 |        568 | hybrid |      0.738 |      0.865 |      0.937 |    0.818 |         0.81  |         0.595 |            0.81  |       0.873 |       0.7   |          0.88  |
| qwen3-0.6b dense           | Qwen/Qwen3-Embedding-0.6B                                   |        596 | dense  |      0.897 |      0.96  |      0.976 |    0.935 |         0.929 |         0.81  |            0.952 |       0.957 |       0.871 |          0.976 |
| qwen3-0.6b + BM25 (hybrid) | Qwen/Qwen3-Embedding-0.6B                                   |        596 | hybrid |      0.714 |      0.881 |      0.929 |    0.805 |         0.81  |         0.548 |            0.786 |       0.875 |       0.664 |          0.876 |

| embedder   |   load_s |   embed_45_pages_s_auto |   cpu_ms_per_query |   cpu_s_45_pages |
|:-----------|---------:|------------------------:|-------------------:|-----------------:|
| hashing    |     0    |                    0    |               0.1  |             0    |
| minilm     |    39.2  |                    0.41 |               9.04 |             0.64 |
| e5-small   |     3.83 |                    0.05 |              10.18 |             0.81 |
| e5-base    |     4.22 |                    0.12 |              21.93 |             2.79 |
| bge-m3     |     3.94 |                    0.24 |              60.49 |             9.97 |
| qwen3-0.6b |     3.31 |                    0.57 |             124.78 |            15.45 |
