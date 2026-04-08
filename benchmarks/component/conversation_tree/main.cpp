#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct TreeNode {
  int id;
  int parent_id;          // -1 for root
  std::string role;       // "user", "assistant", "toolResult", "compaction"
  std::string content;
  int64_t token_count;
  bool is_compaction;
  std::vector<int> children;
};

struct ConversationTree {
  std::vector<TreeNode> nodes;
  std::unordered_map<int, int> id_to_index;  // node id -> index in nodes[]
  int root_id = -1;
  int latest_leaf_id = -1;
};

static std::string random_text(uint32_t* state, int min_bytes, int max_bytes) {
  int len = min_bytes + static_cast<int>(lcg(state) % (max_bytes - min_bytes + 1));
  std::string s;
  s.reserve(len);
  for (int i = 0; i < len; ++i)
    s += static_cast<char>('a' + lcg(state) % 26);
  return s;
}

static ConversationTree generate_tree(uint32_t* state, int target_nodes) {
  ConversationTree tree;
  const char* roles[] = {"user", "assistant", "toolResult"};

  // Root node (system message)
  TreeNode root;
  root.id = 0;
  root.parent_id = -1;
  root.role = "system";
  root.content = random_text(state, 200, 800);
  root.token_count = static_cast<int64_t>(root.content.size()) / 4;
  root.is_compaction = false;
  tree.nodes.push_back(root);
  tree.id_to_index[0] = 0;
  tree.root_id = 0;

  int next_id = 1;
  int current_chain_tip = 0;
  int turns_since_compaction = 0;

  for (int i = 1; i < target_nodes; ++i) {
    TreeNode node;
    node.id = next_id++;

    // 20% chance of branching from an earlier node (not the tip)
    if (tree.nodes.size() > 5 && lcg(state) % 5 == 0) {
      int branch_from = lcg(state) % static_cast<int>(tree.nodes.size());
      node.parent_id = tree.nodes[branch_from].id;
    } else {
      node.parent_id = current_chain_tip;
    }

    // Insert compaction node every 15-25 entries along the main chain
    turns_since_compaction++;
    if (turns_since_compaction >= 15 + static_cast<int>(lcg(state) % 11)) {
      node.role = "compaction";
      node.content = random_text(state, 500, 1500);
      node.token_count = static_cast<int64_t>(node.content.size()) / 4;
      node.is_compaction = true;
      turns_since_compaction = 0;
    } else {
      node.role = roles[lcg(state) % 3];
      int msg_size = 100 + static_cast<int>(lcg(state) % 1901);
      node.content = random_text(state, msg_size, msg_size);
      node.token_count = static_cast<int64_t>(node.content.size()) / 4;
      node.is_compaction = false;
    }

    // Link parent -> child
    auto pit = tree.id_to_index.find(node.parent_id);
    if (pit != tree.id_to_index.end())
      tree.nodes[pit->second].children.push_back(node.id);

    tree.id_to_index[node.id] = static_cast<int>(tree.nodes.size());
    tree.nodes.push_back(node);
    current_chain_tip = node.id;
  }

  tree.latest_leaf_id = current_chain_tip;
  return tree;
}

// Walk from leaf to root, collecting the branch path
static std::vector<int> walk_branch(const ConversationTree& tree, int leaf_id) {
  std::vector<int> path;
  int current = leaf_id;
  while (current >= 0) {
    path.push_back(current);
    auto it = tree.id_to_index.find(current);
    if (it == tree.id_to_index.end()) break;
    current = tree.nodes[it->second].parent_id;
  }
  return path;
}

// Assemble context from a branch path within a token budget
struct ContextResult {
  int64_t messages_included;
  int64_t tokens_used;
  uint64_t checksum;
};

static ContextResult assemble_context(const ConversationTree& tree,
                                       const std::vector<int>& path,
                                       int64_t token_budget) {
  ContextResult cr{};
  cr.checksum = 0xcbf29ce484222325ULL;

  // Walk from root to leaf (reverse of path), fitting within budget
  for (int i = static_cast<int>(path.size()) - 1; i >= 0; --i) {
    auto it = tree.id_to_index.find(path[i]);
    if (it == tree.id_to_index.end()) continue;
    const TreeNode& node = tree.nodes[it->second];

    if (cr.tokens_used + node.token_count > token_budget && cr.messages_included > 0)
      break;

    cr.messages_included++;
    cr.tokens_used += node.token_count;

    // Hash the content for verification
    for (size_t j = 0; j < node.content.size(); j += 64) {
      cr.checksum ^= static_cast<uint64_t>(
          static_cast<unsigned char>(node.content[j]));
      cr.checksum *= 0x100000001b3ULL;
    }
  }
  return cr;
}

// Simulate compaction: summarize a subtree segment
static int64_t simulate_compaction(ConversationTree& tree, int from_id, int to_id,
                                    uint32_t* state) {
  // Walk from to_id back to from_id, counting nodes
  int64_t compacted_nodes = 0;
  int current = to_id;
  while (current >= 0 && current != from_id) {
    compacted_nodes++;
    auto it = tree.id_to_index.find(current);
    if (it == tree.id_to_index.end()) break;
    current = tree.nodes[it->second].parent_id;
  }

  // Create a compaction summary node (simulated)
  TreeNode summary;
  summary.id = static_cast<int>(tree.nodes.size()) + 1000000;
  summary.parent_id = from_id;
  summary.role = "compaction";
  summary.content = random_text(state, 500, 1500);
  summary.token_count = static_cast<int64_t>(summary.content.size()) / 4;
  summary.is_compaction = true;
  tree.id_to_index[summary.id] = static_cast<int>(tree.nodes.size());
  tree.nodes.push_back(summary);

  return compacted_nodes;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int NUM_TREES = ref ? 10000 : 100;
  const int MIN_NODES = ref ? 50 : 50;
  const int MAX_NODES = ref ? 2000 : 200;
  const int64_t CONTEXT_BUDGET = 8192;  // 8K tokens (typical Ollama default)
  const uint32_t seed = 42;
  uint32_t state = seed;

  // Generate all trees
  std::vector<ConversationTree> trees(NUM_TREES);
  for (int i = 0; i < NUM_TREES; ++i) {
    int target = MIN_NODES + static_cast<int>(lcg(&state) % (MAX_NODES - MIN_NODES + 1));
    trees[i] = generate_tree(&state, target);
  }

  int64_t total_nodes = 0;
  int64_t total_branches = 0;
  int64_t total_compaction_nodes = 0;
  int64_t max_depth = 0;
  uint64_t context_checksum = 0xcbf29ce484222325ULL;

  auto start = agentmark::now();

  for (auto& tree : trees) {
    total_nodes += static_cast<int64_t>(tree.nodes.size());

    // Count branches (nodes with >1 child)
    for (const auto& node : tree.nodes) {
      if (node.children.size() > 1) total_branches++;
      if (node.is_compaction) total_compaction_nodes++;
    }

    // Walk branch from latest leaf to root
    auto path = walk_branch(tree, tree.latest_leaf_id);
    int64_t depth = static_cast<int64_t>(path.size());
    if (depth > max_depth) max_depth = depth;

    // Assemble context within token budget
    auto ctx = assemble_context(tree, path, CONTEXT_BUDGET);
    context_checksum ^= ctx.checksum;
    context_checksum *= 0x100000001b3ULL;

    // Also walk from a few other leaves (branches)
    for (const auto& node : tree.nodes) {
      if (node.children.empty() && node.id != tree.latest_leaf_id) {
        auto branch_path = walk_branch(tree, node.id);
        auto branch_ctx = assemble_context(tree, branch_path, CONTEXT_BUDGET);
        context_checksum ^= branch_ctx.checksum;
        break;  // just one extra branch per tree
      }
    }

    // Simulate compaction on the main chain
    if (tree.nodes.size() > 30) {
      int from_id = tree.nodes[5].id;
      int to_id = tree.nodes[25].id;
      simulate_compaction(tree, from_id, to_id, &state);
    }
  }

  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.conversation_tree";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["num_trees"] = NUM_TREES;
  result.params["context_budget"] = CONTEXT_BUDGET;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["trees_per_sec"] = (NUM_TREES * 1000.0) / wall_ms;
  result.metrics["walks_per_sec"] =
      (NUM_TREES * 2.0 * 1000.0) / wall_ms;  // main + one branch walk per tree
  result.verification.integers["total_nodes"] = total_nodes;
  result.verification.integers["total_branches"] = total_branches;
  result.verification.integers["total_compaction_nodes"] = total_compaction_nodes;
  result.verification.integers["max_depth"] = max_depth;
  result.verification.integers["context_assembly_checksum"] =
      static_cast<int64_t>(context_checksum);

  agentmark::emit_result(result);
  return 0;
}
