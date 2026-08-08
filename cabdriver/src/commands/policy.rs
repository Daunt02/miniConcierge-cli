use crate::policy::PolicyConfig;

pub fn execute(policy_path: &str) -> Result<(), String> {
    let config = PolicyConfig::load_from_file(policy_path)?;
    config.print_show();
    Ok(())
}
