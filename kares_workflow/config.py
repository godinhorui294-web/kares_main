"""
kares_workflow.config — workflow configuration: paths, iteration parameters,
model roles, interface contract.

LLM API keys / providers are reused from the root-level config.py to avoid
maintaining them twice.
"""
import os
import sys

# ---- Locate the project root and put the root config.py on the import path ----
# PROJECT_ROOT holds the self-contained resources (prompts/problems/algorithms).
# ROOT_DIR is one level up and may carry the root-level config.py.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(PROJECT_ROOT)

# Prefer the config.py shipped inside PROJECT_ROOT (supports deploying the
# pipeline directory alone); fall back to the repository-level config.py.
_local_cfg_loaded = False
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

try:
    import config as root_config  # PROJECT_ROOT/config.py
    _local_cfg_loaded = True
except ImportError:
    root_config = None

if not _local_cfg_loaded:
    if ROOT_DIR not in sys.path:
        sys.path.insert(0, ROOT_DIR)
    try:
        import config as root_config  # repository-level config.py
    except ImportError as e:  # pragma: no cover
        root_config = None
        print(f"[config] Warning: failed to import config.py ({e}); LLM calls will be unavailable.")

# ==================== Paths ====================
PROBLEMS_DIR = os.path.join(PROJECT_ROOT, "problems")
PROMPTS_DIR = os.path.join(PROJECT_ROOT, "prompts")
BASELINE_DIR = os.path.join(PROJECT_ROOT, "algorithms", "baseline")
OUTPUTS_DIR = os.path.join(PROJECT_ROOT, "outputs")
CANDIDATES_DIR = os.path.join(OUTPUTS_DIR, "candidates")
CHECKPOINTS_DIR = os.path.join(OUTPUTS_DIR, "checkpoints")
LOGS_DIR = os.path.join(OUTPUTS_DIR, "logs")
SEDIMENT_PATH = os.path.join(OUTPUTS_DIR, "sedimented_knowledge.json")

# Knowledge base and instances (self-contained under PROJECT_ROOT)
KB_PATH = os.path.join(PROJECT_ROOT, "knowledge", "knowledge_base_unified.json")
INSTANCES_DIR = os.path.join(PROJECT_ROOT, "instances")

# Knowledge graph (read/write working copy; the unified KB stays read-only)
KG_PATH = os.path.join(PROJECT_ROOT, "knowledge", "knowledge_graph.json")
KG_BACKUP_DIR = os.path.join(PROJECT_ROOT, "knowledge", "_backups")
BASE_SCORE_CACHE_PATH = os.path.join(PROJECT_ROOT, "knowledge", "_base_score_cache.json")

# vi computation -- exponentially weighted moving average (EWMA)
#   Rationale (proposal.md section 3.2): the initial v_i is estimated by the
#   LLM from a paper's experiments and conclusion strength; afterwards vi is
#   updated incrementally by whether children generated from the knowledge
#   outperformed their parents.
#   Update rule (only when success and child_fitness > parent_fitness):
#       obs   = (child_fitness - parent_fitness) / |parent_fitness|   (clamped to [-obs_clamp, obs_clamp])
#       v_new = α·obs + (1-α)·v_old
#   Cold start: without experiment data, vi = base_score (paper-quality prior)
#   Raw experiment logs stay out of the graph and are written to
#   outputs/<run_id>/experiment_log.jsonl
VI_CONFIG = {
    "alpha": 0.3,                 # EWMA smoothing factor: v_new = α·obs + (1-α)·v_old
    "cold_start_vi": "base_score",# vi = base_score when no experiment data (paper prior)
    "improvement_baseline": "parent",  # observation baseline: parent fitness
    "obs_clamp": 1.0,             # observation clamp range
    "label_epsilon": 0.01,        # relative epsilon for label decisions (label_stats bookkeeping only)
    # joint retrieval scoring weights: score = w_sim·sim + w_solve·solve + w_vi·vi
    "joint_w_sim": 0.4,
    "joint_w_solve": 0.3,
    "joint_w_vi": 0.3,
    # legacy hybrid ranking (γ·sim + δ·vi)
    "hybrid_gamma": 0.5,
    "hybrid_delta": 0.5,
}

# Enrichment Agent
ENRICH_EVERY_GENS = 0     # 0 = only at workflow end; >0 = every N generations
ENRICH_SIMILARITY_CAP = 0.85  # discard new knowledge whose TF-IDF similarity to existing nodes exceeds this

# ==================== Iteration parameters ====================
MAX_ITERATIONS = 10          # main closed-loop iterations
BARRIER_MAX_ROUNDS = 3       # max mechanical-barrier repair rounds
BARRIER_QUICK_EVAL_INSTANCES = 3   # instances for in-barrier quick evaluation (0 = skip performance verification)
BARRIER_PERFORMANCE_FLOOR_RATIO = 0.2  # quick-eval mean_fitness must stay above baseline*ratio (<=0 disables)
CODE_GEN_MODE = "base"       # candidate generation mode: "diff" (primary) or "base" (full rewrite)
BARRIER_USE_DIFF = False     # barrier repair strategy: True = SEARCH/REPLACE patches; False = full rewrite
EARLY_STOP_GEN1_FAILS = 2    # stop and analyze when this many gen-1 candidates fail to run (0 = disabled)
DIFF_MAX_RETRIES = 3         # retries for failed diff patch application
POOL_SIZE = 8                # algorithm pool capacity
PATIENCE = 8                 # early stopping: consecutive non-improving generations
RETRIEVE_TOP_K = 5           # number of retrieved knowledge entries
RETRIEVE_RANKING = "joint"   # retrieval ranking: "joint" (sim+solve+vi, default) / "similarity" / "hybrid" / "vi"

# Multiple candidates per generation to enable A/B comparisons of single entries
CANDIDATES_PER_GENERATION = 4    # candidates per generation
KNOWLEDGE_PER_CANDIDATE = 2      # knowledge entries assigned per candidate (2 keeps operator attribution tractable)
KNOWLEDGE_GROUP_NON_OVERLAP = True  # True: disjoint knowledge across candidates; False: share top entries

# Structured operator cards: split the knowledge node's text_for_index into
# composable design-dimension cards so the LLM can borrow a specific mechanism
# and the workflow can attribute vi at dimension level. Dimensions are
# paradigm-agnostic; the paradigm itself (GA/SA/TS/PSO/ACO/ML/...) is a tag on
# the card, not a dimension. This keeps SA acceptance, TS tabu tenure, ACO
# pheromone, etc. representable instead of forcing them into GA slots.
OPERATOR_CARDS_ENABLED = True
OPERATOR_CARD_DIMENSIONS = (
    "encoding", "construction", "exploitation",
    "exploration", "adaptation", "constraint",
)
OPERATOR_CARDS_PER_CANDIDATE = 2  # max operator cards the prompt asks the LLM to declare
REFLECTION_WINDOW = 5        # vertical-reflection lookback window (generations)
EVAL_TIME_BUDGET_PER_INST = 300  # per-instance evaluation timeout (seconds)
EVAL_MAX_WORKERS = 0         # parallel instance evaluations per candidate; 0 = auto (min(8, CPU count)); 1 = serial

# Evaluation budget: every candidate/baseline is pinned to the same compute
# scale (pop 600 x gen 150) with a guaranteed budget of 90000 fitness
# evaluations per instance run (600x150). The workflow passes
# pop_size/generations as kwargs at instantiation (overriding any in-file
# defaults) and counts scheduler simulate()/simulate_decoded() calls.
# The hard ceiling is the budget plus a grace margin: multi-island /
# multi-population structures and algorithms that count the initial
# population as a separate generation may not divide evenly into exactly
# 90000 evaluations, so they may exceed the nominal budget slightly instead
# of being truncated mid-loop. The best-so-far fitness is kept either way.
EVAL_POP_SIZE = 600          # pinned population size (kwarg override)
EVAL_GENERATIONS = 150       # pinned generation count (kwarg override)
EVAL_BUDGET = EVAL_POP_SIZE * EVAL_GENERATIONS  # guaranteed minimum: 90000 evaluations
EVAL_BUDGET_MARGIN = 9000    # grace margin above the budget (10%): hard ceiling 99000
DEFAULT_EVAL_INSTANCES = 0   # 0 = all instances; >0 = first N only (smoke runs)

# ==================== Elite parent pool & layered exploration ====================
ELITE_POOL_SIZE = 4                  # parent sampling pool size (top-N), <= POOL_SIZE
POOL_FAMILY_SEATS = True             # pruning keeps the best candidate of every family (MAP-elites-lite)
LAYERED_CANDIDATES = True            # enable layered candidate scheduling
# default mix (4 per generation): 2 exploit + 1 fuse + 1 explore
CANDIDATE_LAYER_RATIOS = {
    "exploit": 0.50,   # single knowledge + elite parent (exploitation)
    "fuse":    0.25,   # dual-knowledge fusion + elite parent (knowledge-link exploration)
    "explore": 0.25,   # random knowledge beyond top-k + random parent (random exploration)
}
STAGNATION_TRIGGER = 3               # consecutive non-improving generations that trigger an exploration boost
STAGNATION_EXPLORE_RATIO = 0.50      # explore ratio after the boost (overrides 0.25)
RANDOM_EXPLORE_POOL_MULT = 3         # candidate-pool multiplier for random-exploration retrieval
DUAL_FUSE_DIVERSITY_CAP = 0.6        # max TF-IDF similarity between the two fused knowledge entries

# ==================== Adaptive probabilistic knowledge selection ====================
# Switchable alternative to the layered scheme above: all candidates sample via
# reciprocal-rank selection (Eq. 4) with a stagnation-adaptive offset (Eq. 5).
KNOWLEDGE_SELECTION_MODE = "layered"   # "layered" (exploit/fuse/explore) / "adaptive_rank"
ADAPTIVE_NK = 2                # knowledge entries sampled per candidate
ADAPTIVE_POOL_N = 0            # ranked window (top-N entries eligible); 0 = full knowledge base
ADAPTIVE_A_BASE = 2.0          # base offset: selection pressure during normal search
ADAPTIVE_A_MAX = 30.0          # offset cap under prolonged stagnation
ADAPTIVE_GAMMA = 2.5           # growth factor of the offset per stagnant iteration

# ==================== v2 流水线开关 ====================
# PIPELINE_V2=False 时下面所有开关被强制关闭，行为回到论文提交时的流水线，
# 便于复现论文结果；逐项关闭也可以只回退某个环节。
PIPELINE_V2 = True

# 生成端：先产出设计规格（不给代码），验证通过后才落代码
DESIGN_STAGE_ENABLED = PIPELINE_V2
DESIGN_MAX_ROUNDS = 2              # 被验证器拒绝后重新设计的最大轮数
DESIGN_LLM_VERIFY = PIPELINE_V2    # 第二层语义验证（声称借用的算子 vs 设计文本）
DESIGN_REQUIRED_DIMENSIONS = ("encoding", "construction", "exploitation", "exploration")
DESIGN_DIR_NAME = "designs"        # outputs/<run>/designs/
# 设计被验证器否掉后的处理：
#   "fallback" = 退回无规格生成（保住每代候选数）
#   "skip"     = 丢弃该候选（省评估预算，用于量化 verifier 的节省效果）
DESIGN_REJECT_BEHAVIOR = "fallback"

# 生成端：有界工具循环（读实例 / 查接口 / 读基线 / 小样本试跑）
GENERATION_TOOLS_ENABLED = PIPELINE_V2
GENERATION_TOOL_MAX_CALLS = 3
GENERATION_TOOL_QUICK_RUN = PIPELINE_V2
GENERATION_TOOL_QUICK_POP = 60
GENERATION_TOOL_QUICK_GEN = 30
GENERATION_TOOL_QUICK_TIMEOUT = 60
GENERATION_TOOL_QUICK_CEILING = 1800

# 修复端：结构化补丁 + 回归门 + 失败函数定位
# 注意：BARRIER_USE_DIFF（下方 Iteration parameters 段）才是修复策略的唯一开关，
# 这里只放与之独立的两个增强项。
BARRIER_REGRESSION_GATE = PIPELINE_V2
BARRIER_TARGETED_FUNCTIONS = PIPELINE_V2

# 反馈粒度：per-instance 结构化诊断
DIAGNOSTICS_ENABLED = PIPELINE_V2

# 检索：混合打分（BM25 + 字符 n-gram + TF-IDF），"tfidf" 回到论文口径
RETRIEVAL_BACKEND = "hybrid" if PIPELINE_V2 else "tfidf"
RETRIEVAL_BM25_W = 0.5
RETRIEVAL_NGRAM_W = 0.3
RETRIEVAL_TFIDF_W = 0.2

# 可观测性：每次 LLM 调用与运行配置落盘
TRACE_ENABLED = True
TRACE_DIR_NAME = "trace"

# ==================== Model roles ====================
# role -> config_type name in the root config (primary/evaluation/kimi)
MODEL_ROLES = {
    "generation": "primary",     # candidate generation (deepseek-v4-flash)
    "reflection": "evaluation",  # dual-track reflection (qwen-max)
    "barrier": "evaluation",     # barrier evaluation/improvement/verification (qwen-max)
    "design": "evaluation",      # design spec proposal
    "verify": "evaluation",      # design spec verification
}


def get_model_cfg(role: str) -> dict:
    """Return the model config dict (provider/model_name/temperature/max_tokens) for a role."""
    cfg_type = MODEL_ROLES.get(role, "primary")
    if root_config is not None:
        return root_config.get_model_config(cfg_type)
    # fallback defaults
    return {"provider": "deepseek", "model_name": "deepseek-chat",
            "temperature": 0.7, "max_tokens": 16384}


def get_api_key(provider: str) -> str:
    if root_config is not None:
        return root_config.get_api_key(provider)
    return os.environ.get(f"{provider.upper()}_API_KEY", "")


# ==================== Algorithm interface contract ====================
INTERFACE_CONTRACT = """\
The generated algorithm must be a complete, runnable Python file that follows
this contract:

1. [The scheduler is provided by the environment — fixed scoring and constraint
   logic]
   A fixed EnvScheduler is injected at evaluation time; candidate code must
   not modify the fitness formula or the constraint checks.
   Key EnvScheduler interface:
     simulate(chromosome)           # standard entry: chromosome = task_order + uav_assignment (each of length num_tasks)
     simulate_decoded(task_order, uav_assignment)  # core engine: pass the task order and UAV assignment directly
   Scoring formula (fixed): reward=3×value×hp, fly_cost=3×dist, delay=10×overtime, penalty=1000×violation
   Constraints (fixed): scout→firefight→recheck ordering, UAV type matching,
   fuel range, ammunition capacity
   Attributes: num_tasks, num_uavs, tasks, uavs, fire_points, fire_tasks,
         scout_uavs, fighter_uavs, task_type_to_uav_type, base_pos

2. [The encoding design is free]
   The algorithm may use any internal encoding (fire-point priority
   permutations, matrix encodings, priority keys, ...).
   Decode the internal encoding into (task_order, uav_assignment) inside
   evaluate() and call:
     result = scheduler.simulate_decoded(task_order, uav_assignment)
   The standard encoding (task_order+uav_assignment concatenated) can also be
   used directly via:
     result = scheduler.simulate(chromosome)
   task_order: list[int], task IDs starting from 1, length=num_tasks
   uav_assignment: list[int] of UAV IDs, same length as task_order
   A good encoding shrinks the search space and satisfies constraints
   natively, which leads to better solutions.

3. Expose a single [algorithm class] (class name containing one of
   GA / Algorithm / Optimizer / PSO / SA / DE / Search):
     __init__(self, scheduler, **kwargs)
     run(self, verbose: bool = False) -> dict
     - run() returns a dict with at least these fields:
         best_fitness: float
         best_result: dict
         best_individual: list
         evaluation_count: int
         generations_completed: int

4. Use only the Python standard library and numpy (optional); no other
   external packages.
5. No undefined variables / missing imports.
6. The header comment must state the algorithm name, the borrowed knowledge
   sources, and the core innovation of this generation.
7. Defining a scheduler class or modifying the simulate/fitness logic inside
   candidate code is forbidden — the environment scheduler is fixed.
8. [Evaluation budget] The workflow pins pop_size=600 and generations=150
   via kwargs at instantiation (accept them in __init__ via **kwargs) and
   guarantees 90000 scheduler evaluations per run (pop 600 x gen 150). A
   grace margin above that is tolerated (hard ceiling 99000) so island /
   multi-population structures can complete their natural loop; the
   best-so-far fitness is kept when the ceiling is hit. Design your
   population/generation/migration counts around a 90000-evaluation scale
   and avoid extra fitness evaluations outside the pinned loop (e.g. no
   unbounded local search re-evaluations).

See algorithms/baseline/uav_firefighting_soga.py for a reference
implementation (SimpleGA evaluates chromosomes via scheduler.simulate).
"""

# default problem
DEFAULT_PROBLEM = "uav_firefighting"
# UAV firefighting instance glob pattern
DEFAULT_INSTANCE_PATTERN = "firefighting_instance_*.json"


def ensure_output_dirs():
    """Create the runtime output directories."""
    for d in (OUTPUTS_DIR, CANDIDATES_DIR, CHECKPOINTS_DIR, LOGS_DIR, KG_BACKUP_DIR):
        os.makedirs(d, exist_ok=True)
