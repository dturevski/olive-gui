# Chess OCR model

`chess-tiles-v2.onnx` comes from
[Fenshot](https://github.com/scoriiu/fenshot/tree/c7c2255e26ddeab5dcc785916ebdb27b33ee6aed/packages/fenshot/model),
commit `c7c2255e26ddeab5dcc785916ebdb27b33ee6aed`, under the accompanying MIT license.
SHA-256: `883f6a8e639e6d6b6399b3fda0508ad772e3c6f9cefa2e678a13f27b9fa6248d`.

The model takes float32 grayscale tiles shaped `[N,1024]`, normalized to `[0,1]`,
with each tile representing a 32×32 square. Outputs are softmax probabilities
in the order `empty,K,Q,R,B,N,P,k,q,r,b,n,p`. Squares are classified independently;
our adapter uses image row order a8 through h1 and assumes White at the bottom.

The source project's training procedure and data sources are documented in
[`tools/tile-classifier/README.md`](https://github.com/scoriiu/fenshot/blob/c7c2255e26ddeab5dcc785916ebdb27b33ee6aed/tools/tile-classifier/README.md).
Install runtime dependencies with `pip install "yacpdb-common[ocr]"`.
The adapter also includes FENgine-derived preprocessing under `LICENSE.FENgine`.
No additional sibling checkout, TensorFlow installation or external OCR API is
required. Uploads and derived images stay in memory.
